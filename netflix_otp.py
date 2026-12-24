from __future__ import annotations

import json
import logging
import random
import re
import time
import uuid
from typing import Any, Dict, Iterable, Optional
from urllib.parse import quote, urlencode

import requests

logger = logging.getLogger("app.netflix_otp")


class NetflixOTPLogin:

    QUERY_IDS = {
        "clcsLegacyMoneyballInitiateSession": {
            "id": "5152154d-6b61-4333-a738-92dc4ab712bd",
            "version": 102,
        },
        "clcsLegacyMoneyballSubmit": {
            "id": "e8ef3234-6525-4975-8796-1299602e3297",
            "version": 102,
        },
        "clcsScreenUpdate": {
            "id": "8daa70b0-fc21-4b5e-8c7e-ce0f31c8ca66",
            "version": 102,
        },
    }

    TV_PROFILE = {
        "device_type": "NFANDROID2-PRV-TWILIGHT",
        "device_model": "Xiaomi_MiTV-AFMU0",
        "device_name": "MiTV-AFMU0",
        "esn": "NFANDROID2-PRV-TWILIGHT-XIAOMMITV-AFMU0-36179-44063A3885C813583A261CB03DCF37D11B0121BDF898116154210C1C502C02EB",
        "sdk_version": "2026.1.6.0",
        "app_version": "UI-release-20260911_51373-gibbon-r100-darwinql-clientName=tvui-uiExperience=eclipse-uiExperienceTier=standard-nrdjs=v4.4.121_8_g9da807e87-80311=3,87043=2",
        "sw_fingerprint": "13.1.4-26080 R 2026.1 android-34-JPLAYER2 ninja_10==Xiaomi/twilight/twilight:14/UKG3.250107.001/V816.0.25.7.22.UZFAABX:user/release-keys",
        "startup_key": "a6ef023ca37a21473f4bc1c8c0efb172119397ac68e37767b94841b30ae8c302",
        "ql_release": "20260911/51373",
    }

    LOGIN_PROFILE = {
        "device_type": "NFANDROID2-PRV-NVIDIASHIELDANDROIDTV2019",
        "device_model": "NVIDIA_SHIELD Android TV",
        "device_name": "SHIELD Android TV",
        "esn": "NFANDROID2-PRV-NVIDIASHIELDANDROIDTV2019-NVIDISHIELD=ANDROID=TV-32977-0BC3726F8D0D205383EADD5026010BA2B8FD54C9E801DA95E6EE8B6EABCF87B1",
        "sdk_version": "2025.2.3.0",
        "app_version": "UI-release-20260408_44798-gibbon-r100-aui-nrdjs=v3.12.55",
        "sw_fingerprint": (
            "12.1.9-23083 R 2025.2 android-30-JPLAYER2 "
            "ninja_6==NVIDIA/mdarcy/mdarcy:11/RQ1A.210105.003/"
            "7825230_4040.2147:user/release-keys"
        ),
    }

    USER_AGENT = (
        "Netflix/2026.1.6.0 (DEVTYPE=NFANDROID2-PRV-TWILIGHT; "
        "Platform=Android%20Ninja/ninja/13.1.4; Milo=1.0.6353; "
        "build_number=6353; build_sha=6774f443)"
    )

    def __init__(
        self,
        session: Optional[requests.Session] = None,
        msl=None,
    ):
        if session is not None:
            self.session = session
        elif msl is not None and getattr(msl, 'session', None) is not None:
            self.session = msl.session
        else:
            self.session = requests.Session()
        self.msl = msl

    @staticmethod
    def _random_hex() -> str:
        return "".join(random.choice("0123456789ABCDEF") for _ in range(32))

    @staticmethod
    def _walk(node: Any) -> Iterable[Any]:
        yield node
        if isinstance(node, dict):
            for value in node.values():
                yield from NetflixOTPLogin._walk(value)
        elif isinstance(node, list):
            for value in node:
                yield from NetflixOTPLogin._walk(value)
        elif isinstance(node, str):
            try:
                parsed = json.loads(node)
            except Exception:
                return
            yield from NetflixOTPLogin._walk(parsed)

    def _aui_referer(self, launch_uid: str) -> str:
        interaction_id = self._random_hex()[:8].lower()
        p = self.TV_PROFILE
        return (
            f"https://secure.netflix.com/us/tvui/ql/{p['ql_release']}/release_v8/"
            f"darwinBootstrap.js?startup_key={p['startup_key']}&dar=16_9&dh=1080&dw=1920"
            f"&q=iid%3D{interaction_id}%26launchUID%3D{launch_uid}&reg=true"
        )

    def _legacy_referer(self, launch_uid: str) -> str:
        return (
            "https://secure.netflix.com/us/tvui/aui/20260408_44798/release_v8/"
            "auiStartup.js?q=source_type%3D2%26launchUID%3D"
            f"{launch_uid}&dw=1280&dh=720&dar=16_9&reg=false&noMemberTarget=true"
            "&abAllocations=80773_1"
        )

    def _fetch_nfvdid(self) -> None:
        p = self.TV_PROFILE
        url = "https://androidtv.prod.cloud.netflix.com/android/ninja/config"
        params = {
            "responseFormat": "json",
            "progressive": "false",
            "method": "get",
            "routing": "redirect",
            "appType": "ninja",
            "mnf": "XIAOMI",
            "mId": "MITV-AFMU0",
            "appVer": "26080",
            "appVerName": "13.1.4 build 26080",
            "api": "34",
            "modelgroup": "twilight",
            "oemmodel": "",
            "esn": p["esn"],
            "osBoard": "twilight",
            "osDevice": "twilight",
            "osDisplay": "UKG3.250107.001.V816.0.25.7.22.UZFAABX",
            "osFingerprint": "Xiaomi/twilight/twilight:14/UKG3.250107.001/V816.0.25.7.22.UZFAABX:user/release-keys",
            "osCpu": "armeabi-v7a",
            "osProduct": "twilight",
            "socMfr": "Amlogic",
            "socModel": "AMLS905X5M",
            "validation": "ninja_10",
            "ramSizeMB": "1910",
        }
        headers = {
            "User-Agent": self.USER_AGENT,
            "Accept": "*/*",
            "X-Netflix.Client.Request.Name": "androidninjaconfig",
            "X-Netflix.Request.Client.Context": '{"appState":"foreground"}',
            "X-Netflix.request.attempt": "1",
            "X-Netflix.request.id": str(uuid.uuid4()),
            "Connection": "Keep-Alive",
            "Accept-Encoding": "gzip",
        }
        response = self.session.get(url, params=params, headers=headers, timeout=30)
        response.raise_for_status()

    def _bootstrap_tv_ui(self, referer: str) -> None:
        self.session.headers.clear()
        self.session.get(
            referer,
            headers={
                "User-Agent": self.USER_AGENT,
                "Accept": "application/javascript,text/javascript,application/x-javascript",
            },
            timeout=30,
        ).raise_for_status()
        self.session.get(
            "https://nrdp.prod.cloud.netflix.com/healthcheck",
            headers={
                "User-Agent": self.USER_AGENT,
                "Accept": "*/*",
                "x-netflix.context.sdk-version": "2026.1.6.0",
                "X-Netflix.request.id": self._random_hex(),
                "X-Netflix.Request.Client.Context": '{"canvas":"OTHER","feature":"OTHER","appView":"appLoading","appstate":"foreground","reason":"unknown"}',
                "X-Netflix.Request.NonJson.Headers": "true",
                "x-netflix.client.netjs.version": "3.0.9",
                "X-Netflix.request.attempt": "1",
                "Referer": referer,
            },
            timeout=30,
        ).raise_for_status()

    def _path_headers(self, referer: str) -> Dict[str, str]:
        return {
            "User-Agent": self.USER_AGENT,
            "Accept": "*/*",
            "Accept-Encoding": "deflate,gzip",
            "x-netflix.context.sdk-version": "2026.1.6.0",
            "X-Netflix.request.id": self._random_hex(),
            "X-Netflix.Request.Client.Context": '{"canvas":"OTHER","feature":"OTHER","appView":"appLoading","appstate":"foreground","reason":"unknown"}',
            "X-Gibbon-Cache-Control": "no-cache",
            "X-Netflix.request.expiry.timeout": "20000",
            "X-Netflix.Client.Request.Name": "ui/falcorUnclassified",
            "X-Netflix.Request.Routing": '{"control_tag":"auinqtv","path":"/nq/aui/endpoint/%5E1.0.0-tv/pathEvaluator"}',
            "x-netflix.client.last-interacted-days": "0",
            "X-Netflix.Request.NonJson.Headers": "true",
            "x-netflix.client.netjs.version": "3.0.9",
            "X-Netflix.request.attempt": "1",
            "Referer": referer,
        }

    def _run_path_evaluator(self, referer: str, paths: list[str], seed: str) -> None:
        p = self.TV_PROFILE
        params = [
            ("ab_ui_ver", "darwin"),
            ("application_name", "htmltvui"),
            ("application_v", p["app_version"]),
            ("dh", "1080"),
            ("dw", "1920"),
            ("falcor_server", "0.1.0"),
            ("materialize", "true"),
            ("mdxlib_version", "2026.1.6.0"),
            ("nrdapp_version", "2026.1.6.0"),
            ("nrdlib_version", "2026.1.6.0"),
            ("nrdp", "true"),
            ("revision", "latest"),
            ("sdk_version", "2026.1.6.0"),
            ("sw_version", p["sw_fingerprint"]),
            ("tag", "latest"),
            ("ui_sem_ver", "51373.0.0"),
            ("webapiConfigAppName", "htmltvui"),
            ("withSize", "true"),
            ("availableLocales", "zh,ta,ml,ko,te,gu,zh,kn,ur,ja"),
            ("deviceLocale", "en-US"),
            ("deviceModel", p["device_model"]),
            ("deviceName", p["device_name"]),
            ("deviceTypeOverride", p["device_type"]),
            ("esn", p["esn"]),
            ("hasGooglePlayServiceOnTenfoot", "true"),
            ("isSuspendedMode", "false"),
            ("netflixClientPlatform", "tenfootMDS"),
            ("nglVersion", "NGL_3"),
            ("resolution", "1080p"),
            ("secureVLV", "true"),
            ("suppScripts", "Hant,Tibt,Thai,Taml,Sinh,Orya,Mlym,Laoo,Armn,Geor,Kore,Telu,Beng,*,Hebr,Cyrl,Gujr,Hans,Deva,Guru,Cans,Ethi,Cher,Mymr,Knda,Grek,Latn,Arab,Jpan"),
            ("swVersion", p["app_version"]),
            ("ui_trace_tag", "aui-ql"),
            ("inAppSwVersion", p["app_version"]),
        ]
        params.extend(("path", path) for path in paths)
        params.extend([("json", "true"), ("method", "get"), ("seed", seed)])
        url = "https://nrdp26.prod.ftl.netflix.com/nq/tvui/darwin/~750.4467.0/pathEvaluator"
        response = self.session.get(
            url,
            params=params,
            headers=self._path_headers(referer),
            timeout=30,
        )
        if response.status_code != 200:
            raise RuntimeError(
                f"pathEvaluator failed: HTTP {response.status_code} {response.text[:500]}"
            )

    def _request_args(self) -> list[Dict[str, Any]]:
        p = self.LOGIN_PROFILE
        return [
            {"name": "deviceModel", "value": {"stringValue": p["device_model"]}},
            {"name": "deviceName", "value": {"stringValue": p["device_name"]}},
            {"name": "deviceTypeOverride", "value": {"stringValue": p["device_type"]}},
            {"name": "esn", "value": {"stringValue": p["esn"]}},
            {"name": "fetchPartnerStrings", "value": {"booleanValue": False}},
            {"name": "isSuspendedMode", "value": {"booleanValue": False}},
            {"name": "nglVersion", "value": {"stringValue": "NGL_3"}},
            {"name": "resolution", "value": {"stringValue": "720p"}},
            {"name": "secureVLV", "value": {"stringValue": "true"}},
            {"name": "swVersion", "value": {"stringValue": p["app_version"]}},
            {"name": "ui_trace_tag", "value": {"stringValue": "aui-ql"}},
            {"name": "sourceType", "value": {"stringValue": "2"}},
            {"name": "allocAutomation", "value": {"booleanValue": False}},
            {
                "name": "availableLocales",
                "value": {"stringValue": "zh,ta,ml,ko,te,gu,zh,kn,ur,ja"},
            },
            {
                "name": "suppScripts",
                "value": {
                    "stringValue": (
                        "Hant,Tibt,Thai,Taml,Sinh,Orya,Mlym,Laoo,Armn,Geor,"
                        "Kore,Telu,Beng,*,Hebr,Cyrl,Gujr,Hans,Deva,Guru,Cans,"
                        "Ethi,Cher,Mymr,Knda,Grek,Latn,Arab,Jpan"
                    )
                },
            },
            {"name": "deviceLocale", "value": {"stringValue": "en-CA"}},
            {"name": "inAppSwVersion", "value": {"stringValue": p["app_version"]}},
            {"name": "appVersion", "value": {"stringValue": p["app_version"]}},
            {
                "name": "hasGooglePlayServiceOnTenfoot",
                "value": {"booleanValue": True},
            },
            {"name": "ab_ui_ver", "value": {"stringValue": "darwin"}},
            {"name": "application_name", "value": {"stringValue": "htmltvui"}},
            {"name": "application_v", "value": {"stringValue": p["app_version"]}},
            {"name": "dh", "value": {"stringValue": "720"}},
            {"name": "dw", "value": {"stringValue": "1280"}},
            {"name": "falcor_server", "value": {"stringValue": "0.1.0"}},
            {"name": "materialize", "value": {"booleanValue": True}},
            {"name": "mdxlib_version", "value": {"stringValue": p["sdk_version"]}},
            {"name": "nrdapp_version", "value": {"stringValue": p["sdk_version"]}},
            {"name": "nrdlib_version", "value": {"stringValue": p["sdk_version"]}},
            {"name": "nrdp", "value": {"booleanValue": True}},
            {"name": "revision", "value": {"stringValue": "latest"}},
            {"name": "sdk_version", "value": {"stringValue": p["sdk_version"]}},
            {"name": "sw_version", "value": {"stringValue": p["sw_fingerprint"]}},
            {"name": "tag", "value": {"stringValue": "latest"}},
            {"name": "ui_sem_ver", "value": {"stringValue": "44798.0.0"}},
            {"name": "webapiConfigAppName", "value": {"stringValue": "htmltvui"}},
            {"name": "withSize", "value": {"booleanValue": True}},
        ]

    def _graphql_headers(self, operation: str, referer: str) -> Dict[str, str]:
        trace_uuid = str(uuid.uuid4())
        p = self.LOGIN_PROFILE
        return {
            "Language": "en-US,en",
            "User-Agent": self.USER_AGENT,
            "Accept": "*/*",
            "Accept-Language": "en-US,en",
            "Accept-Encoding": "deflate,gzip",
            "Content-Type": "application/json",
            "Connection": "Keep-Alive",
            "x-netflix.context.sdk-version": "2025.2.3.0",
            "X-Netflix.request.id": self._random_hex(),
            "X-Netflix.Request.Client.Context": '{"canvas":"OTHER","feature":"OTHER","appView":"appLoading","appstate":"foreground","reason":"unknown"}',
            "X-Gibbon-Cache-Control": "no-cache",
            "x-netflix.request.expiry.timeout": "20000",
            "x-Netflix.context.app-version": "44798.0.0",
            "x-Netflix.context.cloud-games-enabled": "false",
            "X-Netflix.context.device-height": "720",
            "x-Netflix.context.device-image-capability": "scalingFactor=1.0;supportedFormats=jpg,png,astc",
            "x-Netflix.context.dt": "undefined",
            "x-Netflix.context.hawkins-version": "5.13.0",
            "x-Netflix.context.locales": '["en-US","en"]',
            "X-Netflix.context.ui-flavor": "photon",
            "X-Netflix.request.device-model": p["device_model"],
            "X-Netflix.request.is-suspended": "false",
            "x-netflix.request.clcs.bucket": "high",
            "X-Netflix.request.toplevel.uuid": trace_uuid,
            "X-Netflix.tracing.cl.userActionId": trace_uuid,
            "x-netflix.client.last-interacted-days": "0",
            "X-Netflix.Request.NonJson.Headers": "true",
            "x-netflix.client.netjs.version": "3.0.5",
            "X-Netflix.request.attempt": "1",
            "X-Netflix.context.operation-name": operation,
            "Referer": referer,
        }

    def _graphql(self, operation: str, variables: Dict[str, Any], referer: str) -> Dict[str, Any]:
        p = self.LOGIN_PROFILE
        url = (
            "https://nrdp.prod.cloud.netflix.com/graphql"
            f"?device_type={p['device_type']}"
            f"&esn={quote(p['esn'], safe='')}"
            f"&o={operation}"
        )
        body = {
            "extensions": {"persistedQuery": self.QUERY_IDS[operation]},
            "operationName": operation,
            "query": None,
            "variables": variables,
        }
        response = self.session.post(
            url,
            json=body,
            headers=self._graphql_headers(operation, referer),
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()
        if data.get("errors"):
            raise RuntimeError(json.dumps(data["errors"], ensure_ascii=False)[:1200])
        return data

    def _extract_flow_data(self, response_json: Dict[str, Any]) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for value in self._walk(response_json):
            if not isinstance(value, dict):
                continue
            tracking_info = value.get("trackingInfo")
            if isinstance(tracking_info, str) and tracking_info:
                try:
                    tracking = json.loads(tracking_info)
                except Exception:
                    tracking = {}
                if tracking.get("clcsSessionId") and not result.get("clcsSessionId"):
                    result["clcsSessionId"] = tracking["clcsSessionId"]
                if tracking.get("clcsRenditionId"):
                    result["renditionId"] = tracking["clcsRenditionId"]
            payload_json = value.get("payloadJson")
            if isinstance(payload_json, str) and payload_json:
                try:
                    payload = json.loads(payload_json)
                except Exception:
                    payload = {}
                if payload.get("flwssn") and not result.get("flowSessionId"):
                    result["flowSessionId"] = payload["flwssn"]
                if payload.get("mode"):
                    result["mode"] = payload["mode"]
                if payload.get("flow"):
                    result["flow"] = payload["flow"]
            if value.get("membershipStatus"):
                result["membershipStatus"] = value["membershipStatus"]
        return result

    def _extract_server_state(self, payload: Dict[str, Any]) -> Optional[str]:
        for node in self._walk(payload):
            if isinstance(node, dict) and isinstance(node.get("serverState"), str):
                return node["serverState"]
        return None

    def _extract_poll_state(self, payload: Dict[str, Any]) -> Optional[str]:
        for node in self._walk(payload):
            if (
                isinstance(node, dict)
                and node.get("effectType") == "CLCSPollForScreenUpdate"
                and isinstance(node.get("serverScreenUpdate"), str)
            ):
                return node["serverScreenUpdate"]
        return None

    def _extract_continue_action(self, payload: Dict[str, Any]) -> Optional[str]:
        for node in self._walk(payload):
            if (
                isinstance(node, dict)
                and node.get("effectType") == "CLCSRequestScreenUpdate"
                and node.get("loggingCommand") == "SubmitCommand"
                and isinstance(node.get("serverScreenUpdate"), str)
            ):
                return node["serverScreenUpdate"]
        return None

    def _tvcode_info(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        code_raw = ""
        activation_url = ""
        expires_in = None
        expiry_keys = {
            "expires_in", "expiresIn", "expiration", "expirationSeconds",
            "expiresInSeconds", "codeExpiresIn", "rendezvousCodeExpiresIn",
            "ttl", "ttlSeconds",
        }

        for node in self._walk(payload):
            if isinstance(node, dict):
                if node.get("testId") == "login-qr-pin":
                    candidate = node.get("code")
                    if isinstance(candidate, (str, int)) and str(candidate).strip():
                        code_raw = str(candidate).strip()
                if expires_in is None:
                    for key in expiry_keys:
                        if key in node:
                            try:
                                parsed = int(float(node[key]))
                            except (TypeError, ValueError):
                                parsed = 0
                            if parsed > 0:
                                expires_in = parsed
                                break
            elif isinstance(node, str) and not activation_url:
                match = re.search(r"(?i)(?:https?://)?(?:www\.)?netflix\.com/tv2(?:[/?#][^\s\"'<>]*)?", node)
                if match:
                    activation_url = match.group(0)
                    if not activation_url.lower().startswith("http"):
                        activation_url = "https://" + activation_url

        if not code_raw:
            text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            match = re.search(r'"testId":"login-qr-pin".*?"code":"([\d-]+)"', text, flags=re.S)
            if match:
                code_raw = match.group(1)
            if not activation_url:
                match = re.search(r"(?i)(?:https?://)?(?:www\.)?netflix\.com/tv2(?:[/?#][^\s\"'<>]*)?", text)
                if match:
                    activation_url = match.group(0)
                    if not activation_url.lower().startswith("http"):
                        activation_url = "https://" + activation_url

        if not code_raw:
            return {}
        return {
            "code": code_raw.replace("-", ""),
            "code_display": code_raw,
            "activation_url": activation_url or "https://netflix.com/tv2",
            "expires_in": expires_in or 600,
        }

    def _auth_cookies(self) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for cookie in self.session.cookies:
            if cookie.name in ("NetflixId", "SecureNetflixId", "nfvdid", "gsid") and cookie.value:
                result[cookie.name] = cookie.value
        return result

    def login(self) -> Dict[str, str]:
        launch_uid = str(uuid.uuid4())
        aui_referer = self._aui_referer(launch_uid)
        legacy_referer = self._legacy_referer(launch_uid)

        logger.debug("Preparing Netflix OTP session")
        self._bootstrap_tv_ui(aui_referer)
        self._run_path_evaluator(
            aui_referer,
            [
                '["aui",["appconfig","partnerData","requestContext","userContext"]]',
                '["aui","truths",["project.bao.ui.enabled","tvui.aui.bugsnag.enabled","tvui.aui.clcs.enabled","tvui.aui.improvedPollingModeMismatchCheck.enabled","tvui.aui.partner.bundle.server.driven.tou.enabled","tvui.aui.partner.fullHd.enabled","tvui.aui.preApp.enabled","tvui.aui.showDeviceSupportMenu.enabled","tvui.aui.speech.enabled","tvui.aui.welcomeContentLandingPointer.enabled","tvui.gibbon.aui.enableRouteTransition.enabled","tvui.gibbon.aui.fetchAllTranslationsWithGql","tvui.gibbon.aui.fetchAllTranslationsWithGqlVerboseLogging","tvui.gibbon.aui.flushFontsOnStartup","tvui.gibbon.aui.useNetflixSans"]]',
            ],
            "0.7002274648406179",
        )

        if self.msl is None:
            raise RuntimeError("OTP login requires the initialized Phone MSL session")

        logger.debug("Minting Netflix authentication cookies through MSL")
        minted = self.msl.mint_cookies(referer=aui_referer)
        logger.debug(
            "MSL mintCookies returned auth cookies: %s",
            bool(minted.get("NetflixId") and minted.get("SecureNetflixId")),
        )

        self._run_path_evaluator(
            aui_referer,
            [
                '["aui","unsupportedLanguageImage"]',
                '["aui","countryProps","cross-platform-ui",["cancelBundleUponPartnerPause","preTaxDisclaimerOnPrice","show_kr_footer_disclaimer","show_paid_button_label_when_not_free","signup_tou_checkbox"]]',
                '["aui","countryProps","tvui",["shouldReorderName","showPrivacyStatementText"]]',
            ],
            "0.6825750436070701",
        )

        request_args = self._request_args()
        init_data = self._graphql(
            "clcsLegacyMoneyballInitiateSession",
            {
                "action": "",
                "flow": "tenfootSignUp",
                "hasGooglePlayService": False,
                "imageFormat": "ASTC",
                "inputFields": [],
                "legacyRequestArguments": request_args,
                "mode": "none",
                "resolutionMode": "TV_720P",
                "supportedVideoFormat": "mp4",
            },
            legacy_referer,
        )

        flow = self._extract_flow_data(init_data)
        flow_session_id = flow.get("flowSessionId", "")
        clcs_session_id = flow.get("clcsSessionId", "")
        if not flow_session_id or not clcs_session_id:
            raise RuntimeError(
                "Failed to start Netflix OTP login: "
                + json.dumps(init_data, ensure_ascii=False)[:1000]
            )

        server_state = self._extract_server_state(init_data)
        if not server_state:
            raise RuntimeError("Netflix OTP initiateSession returned no serverState")

        submit_data = self._graphql(
            "clcsLegacyMoneyballSubmit",
            {
                "action": "signInAction",
                "flow": "tenfootSignUp",
                "flwssn": flow_session_id,
                "imageFormat": "ASTC",
                "inputFields": [],
                "mode": "welcomeContentLanding",
                "requestArguments": request_args,
                "resolutionMode": "TV_720P",
                "serverState": server_state,
            },
            legacy_referer,
        )

        server_state = self._extract_server_state(submit_data) or server_state
        poll_state = self._extract_poll_state(submit_data)
        if not poll_state:
            raise RuntimeError("Netflix OTP sign-in response returned no polling state")

        code_info = self._tvcode_info(submit_data)
        current_code = code_info.get("code", "")
        if not current_code:
            raise RuntimeError("Netflix OTP sign-in response returned no activation code")

        logger.info("=" * 60)
        logger.info("Go to: %s", code_info["activation_url"])
        logger.info("Enter code: %s", code_info["code_display"])
        logger.info("=" * 60)
        print(
            f"[Netflix OTP] Go to: {code_info['activation_url']} | Enter code: {code_info['code_display']}",
            flush=True,
        )
        logger.info("Polling for activation every 5 seconds")

        created_at = time.time()
        expires_in = int(code_info.get("expires_in") or 600)
        continue_action = None

        while time.time() - created_at < expires_in:
            time.sleep(5)
            poll_data = self._graphql(
                "clcsScreenUpdate",
                {
                    "imageFormat": "PNG",
                    "resolutionMode": "TV_720P",
                    "serverScreenUpdate": poll_state,
                    "serverState": server_state,
                },
                legacy_referer,
            )
            server_state = self._extract_server_state(poll_data) or server_state
            poll_state = self._extract_poll_state(poll_data) or poll_state
            continue_action = self._extract_continue_action(poll_data)
            if continue_action:
                logger.info("Activation successful")
                break

            updated = self._tvcode_info(poll_data)
            updated_code = updated.get("code", "")
            if updated_code and updated_code != current_code:
                current_code = updated_code
                created_at = time.time()
                expires_in = int(updated.get("expires_in") or expires_in)
                logger.info("=" * 60)
                logger.info("Go to: %s", updated.get("activation_url") or code_info["activation_url"])
                logger.info("Enter code: %s", updated.get("code_display") or updated_code)
                logger.info("=" * 60)
                print(
                    f"[Netflix OTP] Go to: {updated.get('activation_url') or code_info['activation_url']} | Enter code: {updated.get('code_display') or updated_code}",
                    flush=True,
                )

        if not continue_action:
            raise RuntimeError("Netflix OTP activation code expired")

        login_data = self._graphql(
            "clcsScreenUpdate",
            {
                "imageFormat": "PNG",
                "inputFields": [],
                "resolutionMode": "TV_720P",
                "serverScreenUpdate": json.dumps(continue_action, separators=(",", ":")),
                "serverState": server_state,
            },
            legacy_referer,
        )

        flow_result = self._extract_flow_data(login_data)
        membership = flow_result.get("membershipStatus", "")
        cookies = self._auth_cookies()
        if not cookies.get("NetflixId") or not cookies.get("SecureNetflixId"):
            raise RuntimeError("Netflix OTP login did not return NetflixId/SecureNetflixId")
        if membership and membership != "CURRENT_MEMBER":
            raise RuntimeError(f"Netflix OTP membership status: {membership}")
        return cookies
