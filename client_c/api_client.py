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


def list_orders():
    return _request("GET", "/api/v1/c/orders")


def get_order_plan(order_id: int):
    return _request("GET", f"/api/v1/c/orders/{order_id}/plan")


def confirm_mount(order_id: int, payload: dict):
    return _request("POST", f"/api/v1/c/orders/{order_id}/confirm", payload=payload)


def return_no_power(order_id: int, payload: dict):
    return _request("POST", f"/api/v1/c/orders/{order_id}/return-no-power", payload=payload)


def get_handed_zones():
    return _request("GET", "/api/v1/c/zones/handed")


def get_summary():
    return _request("GET", "/api/v1/c/summary")


def get_summary_filtered(only_decision: bool = False, zone_code: str = ""):
    params = {"only_decision": str(only_decision).lower()}
    if zone_code:
        params["zone_code"] = zone_code
    return _request("GET", "/api/v1/c/summary", params=params)


def save_filter(code: str, profile: str, filter_json: dict):
    return _request(
        "POST",
        "/api/v1/c/filters",
        payload={"code": code, "profile": profile, "filter_json": filter_json},
    )