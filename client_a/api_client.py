import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_BASE = "http://127.0.0.1:8000"


class ApiError(Exception):
    def __init__(self, message, status=None, payload=None):
        super().__init__(message)
        self.status = status
        self.payload = payload or {}


def _request(method: str, path: str, payload=None, params=None):
    url = API_BASE + path
    if params:
        url += "?" + urlencode(params)
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except Exception:
            body = {"detail": raw}
        raise ApiError(body.get("detail") or f"HTTP {e.code}", status=e.code, payload=body) from e
    except URLError as e:
        raise ApiError(f"Сервис недоступен: {e.reason}") from e


def get_health():
    return _request("GET", "/health")


def get_zones_plans():
    return _request("GET", "/api/v1/a/zones/plans")


def get_zone_blocks(zone_id: int, seats_count: int, need_power: bool):
    return _request(
        "GET",
        f"/api/v1/a/zones/{zone_id}/blocks",
        params={"seats_count": seats_count, "need_power": str(need_power).lower()},
    )


def create_case(payload: dict):
    return _request("POST", "/api/v1/a/cases", payload=payload)


def list_my_cases(exhibitor_code: str = "E4"):
    return _request("GET", "/api/v1/a/cases", params={"exhibitor_code": exhibitor_code})


def get_case(case_id: int):
    return _request("GET", f"/api/v1/a/cases/{case_id}")


def submit_revision(case_id: int, payload: dict):
    return _request("POST", f"/api/v1/a/cases/{case_id}/revisions", payload=payload)


def replacement_response(case_id: int, payload: dict):
    return _request("POST", f"/api/v1/a/cases/{case_id}/replacement-response", payload=payload)


def compare_revisions(case_id: int, from_version: int, to_version: int):
    return _request(
        "GET",
        f"/api/v1/a/cases/{case_id}/compare",
        params={"from_version": from_version, "to_version": to_version},
    )