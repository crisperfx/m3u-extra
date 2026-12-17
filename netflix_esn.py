import hashlib
import hmac
import re


class WireFormatError(ValueError):
    pass


def _read_varint(data: bytes, offset: int = 0):
    value = 0
    shift = 0
    while offset < len(data) and shift < 70:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return value, offset
        shift += 7
    raise WireFormatError("Invalid or truncated protobuf varint")


def _parse_wire(data: bytes):
    data = bytes(data)
    fields = []
    offset = 0
    while offset < len(data):
        tag, offset = _read_varint(data, offset)
        number = tag >> 3
        wire = tag & 7
        if number <= 0:
            raise WireFormatError("Invalid protobuf field number")
        if wire == 0:
            value, offset = _read_varint(data, offset)
        elif wire == 1:
            if offset + 8 > len(data):
                raise WireFormatError("Truncated fixed64 field")
            value = data[offset:offset + 8]
            offset += 8
        elif wire == 2:
            length, offset = _read_varint(data, offset)
            end = offset + length
            if end > len(data):
                raise WireFormatError("Truncated length-delimited field")
            value = data[offset:end]
            offset = end
        elif wire == 5:
            if offset + 4 > len(data):
                raise WireFormatError("Truncated fixed32 field")
            value = data[offset:offset + 4]
            offset += 4
        else:
            raise WireFormatError(f"Unsupported protobuf wire type {wire}")
        fields.append((number, wire, value))
    return fields


def _first(fields, number, wire=None, default=None):
    for found_number, found_wire, value in fields:
        if found_number == number and (wire is None or found_wire == wire):
            return value
    return default


def _decode_name_value(data: bytes):
    fields = _parse_wire(data)
    name = _first(fields, 1, 2, b"")
    value = _first(fields, 2, 2, b"")
    return name.decode("utf-8", "replace"), value.decode("utf-8", "replace")


def decode_client_identification(blob: bytes):
    fields = _parse_wire(blob)
    token = _first(fields, 2, 2)
    if token is None:
        raise WireFormatError("ClientIdentification token not found")
    client_info = {}
    for number, wire, value in fields:
        if number == 3 and wire == 2:
            name, text = _decode_name_value(value)
            if name:
                client_info[name] = text
    return bytes(token), client_info


def _device_certificate(token: bytes):
    signed = _parse_wire(token)
    certificate = _first(signed, 1, 2)
    if not certificate:
        raise WireFormatError("Device certificate not found in ClientIdentification token")
    return _parse_wire(certificate)


def extract_system_id(token: bytes):
    try:
        value = _first(_device_certificate(token), 5, 0)
        return int(value) if value is not None else None
    except (WireFormatError, TypeError, ValueError):
        return None


def _certificate_identity(token: bytes) -> bytes:
    try:
        serial = _first(_device_certificate(token), 2, 2)
        if serial:
            return bytes(serial).hex().upper().encode("ascii")
    except (WireFormatError, TypeError, ValueError):
        pass
    return b""


def _tokens(value):
    text = re.sub(r"[^A-Z0-9]+", "-", str(value or "").upper()).strip("-")
    return [item for item in text.split("-") if item]


def _source_identity(info):
    company = info.get("company_name") or info.get("ro.product.manufacturer") or "UNKNOWN"
    model = info.get("model_name") or info.get("ro.product.model") or ""
    device = info.get("device_name") or info.get("ro.product.device") or ""
    product = info.get("product_name") or info.get("ro.product.name") or ""
    arch = info.get("architecture_name") or info.get("ro.product.cpu.abi") or ""
    return str(company), str(model), str(device), str(product), str(arch)


def _phone_identity(info):
    company_raw, model_raw, device_raw, product_raw, arch_raw = _source_identity(info)
    haystack = " ".join((company_raw, model_raw, device_raw, product_raw, arch_raw)).upper()
    legal = {
        "ELECTRONICS", "ELECTRONIC", "LTD", "LIMITED", "INC", "INCORPORATED",
        "CORP", "CORPORATION", "CO", "COMPANY", "TECHNOLOGY", "TECHNOLOGIES",
    }
    company_tokens = [item for item in _tokens(company_raw) if item not in legal]
    company = (company_tokens[0] if company_tokens else "UNKNOWN")[:12]
    if "ONIDA" in haystack:
        company = "ONIDA"
    if re.search(r"(?:^|[^A-Z0-9])X86(?:[_-]?64)?(?:[^A-Z0-9]|$)", haystack) or "GENERIC_X86" in haystack:
        model = "X86"
    else:
        noise = {
            "ANDROID", "ANDROIDTV", "ANDROID-TV", "GENERIC", "GOOGLE", "SDK", "BUILT",
            "FOR", "DEVICE", "ELECTRONICS", "ELECTRONIC", "LTD", "LIMITED", "AOSP",
            "SMART", "TELEVISION",
        }

        def candidate(raw):
            values = [item for item in _tokens(raw) if item not in noise]
            with_digits = [item for item in values if 2 <= len(item) <= 14 and any(ch.isdigit() for ch in item)]
            if with_digits:
                return with_digits[0]
            useful = [item for item in values if 2 <= len(item) <= 14]
            return useful[0] if useful else None

        model = candidate(model_raw) or candidate(device_raw) or candidate(product_raw) or candidate(arch_raw) or "DEVICE"
    return company, model


def _netflix_suffix(device_identity: bytes) -> str:
    if not device_identity:
        raise ValueError("Device certificate serial is required for ESN generation")
    spoid = hashlib.sha256(bytes(device_identity) + b"com.netflix.samurai").digest()
    return hmac.new(b"20MNetflix2010", spoid, hashlib.sha256).hexdigest().upper()


def generate_esn(device_client_id_blob: bytes) -> str:
    token, client_info = decode_client_identification(bytes(device_client_id_blob))
    system_id = extract_system_id(token)
    identity = _certificate_identity(token)
    if not identity:
        raise ValueError("Device certificate serial not found in device_client_id_blob")
    company, model = _phone_identity(client_info)
    suffix = _netflix_suffix(identity)
    return f"NFANDROID1-PRV-P-{company}-{model}-{system_id or 0}-{suffix}"
