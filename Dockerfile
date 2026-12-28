FROM alpine:3.21 AS ndl-build

ARG NDL_COMMIT=7849be8437148b33324d5ba298804d49d3add3d8
ARG DOTNET_SDK_VERSION=10.0.300
ARG TARGETARCH

RUN apk add --no-cache \
      bash \
      wget \
      tar \
      clang \
      build-base \
      cmake \
      icu-dev \
      icu-data-full \
      zlib-static \
      openssl-dev \
      openssl-libs-static \
 && for t in aarch64-linux-gnu x86_64-linux-gnu; do ln -sf "$(command -v objcopy)" "/usr/local/bin/${t}-objcopy"; done

RUN case "${TARGETARCH:-amd64}" in amd64) echo x64 ;; arm64) echo arm64 ;; *) echo "unsupported arch ${TARGETARCH}" >&2; exit 1 ;; esac > /tmp/dotnet-arch \
 && wget -nv "https://builds.dotnet.microsoft.com/dotnet/Sdk/${DOTNET_SDK_VERSION}/dotnet-sdk-${DOTNET_SDK_VERSION}-linux-musl-$(cat /tmp/dotnet-arch).tar.gz" -O /tmp/dotnet-sdk.tar.gz \
 && mkdir -p /opt/dotnet \
 && tar -xzf /tmp/dotnet-sdk.tar.gz -C /opt/dotnet \
 && rm -f /tmp/dotnet-sdk.tar.gz

ENV PATH="/opt/dotnet:${PATH}" \
    DOTNET_CLI_TELEMETRY_OPTOUT=1 \
    DOTNET_NOLOGO=1

WORKDIR /src

RUN wget -nv "https://codeload.github.com/nilaoda/N_m3u8DL-RE/tar.gz/${NDL_COMMIT}" -O /tmp/ndl-src.tar.gz \
 && tar -xzf /tmp/ndl-src.tar.gz -C /src --strip-components=1 \
 && rm -f /tmp/ndl-src.tar.gz \
 && dotnet publish src/N_m3u8DL-RE -r "linux-musl-$(cat /tmp/dotnet-arch)" -c Release -o /out

FROM python:3.12-slim AS bento4-build

# Bento4 only publishes x86_64 Linux binaries, so build mp4decrypt from source.
ARG BENTO4_VERSION=1.6.0-641

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl cmake make g++ \
 && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL "https://codeload.github.com/axiomatic-systems/Bento4/tar.gz/refs/tags/v${BENTO4_VERSION}" -o /tmp/bento4.tar.gz \
 && mkdir -p /src/bento4 \
 && tar -xzf /tmp/bento4.tar.gz -C /src/bento4 --strip-components=1 \
 && cmake -S /src/bento4 -B /src/bento4/build -DCMAKE_BUILD_TYPE=Release \
 && cmake --build /src/bento4/build --target mp4decrypt -j"$(nproc)" \
 && install -m 0755 /src/bento4/build/mp4decrypt /out-mp4decrypt

FROM python:3.12-slim

ARG TARGETARCH
ARG FFMPEG_RELEASE=autobuild-2026-12-18-12-47
ARG FFMPEG_BUILD=ffmpeg-n9.1-55-g7b14643730
ARG FFMPEG_VARIANT=gpl-9.1
ARG DENO_VERSION=2.9.8
ARG TTYD_VERSION=1.7.7
ARG UNSHACKLE_REF=dev
ARG SHAKA_PACKAGER_VERSION=2.6.1

LABEL org.opencontainers.image.source="https://github.com/crisperfx/m3u-extra" \
      org.opencontainers.image.description="Webinterface voor N_m3u8DL-RE en YouTube-downloads"

ENV PYTHONUNBUFFERED=1 \
    DOWNLOAD_DIR=/downloads \
    SETTINGS_DIR=/settings \
    NDL_BINARY=/usr/local/bin/N_m3u8DL-RE \
    YOUTUBE_DL_BINARY=/usr/local/bin/yt-dlp \
    YOUTUBE_COOKIES_FILE=/settings/youtube-cookies.txt \
    FFMPEG_BINARY=/usr/bin/ffmpeg \
    MP4DECRYPT_BINARY=/usr/local/bin/mp4decrypt

RUN case "${TARGETARCH:-amd64}" in amd64) ffarch=linux64 ;; arm64) ffarch=linuxarm64 ;; *) echo "unsupported arch ${TARGETARCH}" >&2; exit 1 ;; esac \
  && apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates curl git unzip xz-utils mkvtoolnix libstdc++6 \
  && curl -fsSL "https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/${FFMPEG_RELEASE}/${FFMPEG_BUILD}-${ffarch}-${FFMPEG_VARIANT}.tar.xz" -o /tmp/ffmpeg.tar.xz \
  && mkdir -p /tmp/ffmpeg \
  && tar -xJf /tmp/ffmpeg.tar.xz -C /tmp/ffmpeg --strip-components=2 \
  && test -x /tmp/ffmpeg/ffmpeg \
  && test -x /tmp/ffmpeg/ffprobe \
  && cp /tmp/ffmpeg/ffmpeg /tmp/ffmpeg/ffprobe /usr/local/bin/ \
  && chmod 0755 /usr/local/bin/ffmpeg /usr/local/bin/ffprobe \
  && ln -sf /usr/local/bin/ffmpeg /usr/bin/ffmpeg \
  && ln -sf /usr/local/bin/ffprobe /usr/bin/ffprobe \
  && /usr/bin/ffmpeg -version \
  && rm -rf /tmp/ffmpeg /tmp/ffmpeg.tar.xz /var/lib/apt/lists/*

RUN case "${TARGETARCH:-amd64}" in amd64) denoarch=x86_64 ;; arm64) denoarch=aarch64 ;; *) echo "unsupported arch ${TARGETARCH}" >&2; exit 1 ;; esac \
  && curl -fsSL "https://github.com/denoland/deno/releases/download/v${DENO_VERSION}/deno-${denoarch}-unknown-linux-gnu.zip" -o /tmp/deno.zip \
  && unzip -q /tmp/deno.zip -d /usr/local/bin \
  && chmod 0755 /usr/local/bin/deno \
  && rm -f /tmp/deno.zip \
  && deno --version

RUN case "${TARGETARCH:-amd64}" in amd64) ttydarch=x86_64 ;; arm64) ttydarch=aarch64 ;; *) echo "unsupported arch ${TARGETARCH}" >&2; exit 1 ;; esac \
  && curl -fsSL "https://github.com/tsl0922/ttyd/releases/download/${TTYD_VERSION}/ttyd.${ttydarch}" -o /usr/local/bin/ttyd \
  && chmod 0755 /usr/local/bin/ttyd \
  && ttyd --version

RUN python -m venv /opt/unshackle \
  && /opt/unshackle/bin/pip install --no-cache-dir "https://github.com/unshackle-dl/unshackle/archive/refs/heads/${UNSHACKLE_REF}.tar.gz" \
  && /opt/unshackle/bin/pip install --no-cache-dir tldextract \
  && ln -sf /opt/unshackle/bin/unshackle /usr/local/bin/unshackle \
  && test -x /usr/local/bin/unshackle

COPY patches/patch_unshackle.py /tmp/patch_unshackle.py
RUN /opt/unshackle/bin/python /tmp/patch_unshackle.py \
  && rm -f /tmp/patch_unshackle.py

RUN case "${TARGETARCH:-amd64}" in amd64) shakaarch=x64 ;; arm64) shakaarch=arm64 ;; *) echo "unsupported arch ${TARGETARCH}" >&2; exit 1 ;; esac \
  && curl -fsSL "https://github.com/shaka-project/shaka-packager/releases/download/v${SHAKA_PACKAGER_VERSION}/packager-linux-${shakaarch}" -o /usr/local/bin/packager \
  && chmod 0755 /usr/local/bin/packager \
  && ln -sf /usr/local/bin/packager /usr/local/bin/shaka-packager \
  && packager --version

COPY --from=ndl-build /out/N_m3u8DL-RE /usr/local/bin/N_m3u8DL-RE

RUN chmod 0755 /usr/local/bin/N_m3u8DL-RE

COPY --from=bento4-build /out-mp4decrypt /usr/local/bin/mp4decrypt

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py ./
COPY netflix_drm.py ./
COPY netflix_esn.py ./
COPY netflix_otp.py ./
COPY start-app.sh /usr/local/bin/start-app.sh
COPY templates/ ./templates/
COPY static/ ./static/

RUN pip install --no-cache-dir ruamel.yaml
RUN chmod 0755 /usr/local/bin/start-app.sh

EXPOSE 8000 7681

ENTRYPOINT ["/usr/local/bin/start-app.sh"]
