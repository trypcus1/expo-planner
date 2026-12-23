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


def get_diagnostics():
    return _request("GET", "/diagnostics")


def get_meta():
    return _request("GET", "/api/v1/b/meta")


def get_map(zone_id: int, free_only: bool = False, search: str = "", revision_id=None):
    params = {"zone_id": zone_id, "free_only": str(free_only).lower(), "search": search}
    if revision_id is not None:
        params["revision_id"] = revision_id
    return _request("GET", "/api/v1/b/map", params=params)


def propose_block(grid_revision_id: int, seats_count: int):
    return _request(
        "GET",
        "/api/v1/b/block/propose",
        params={"grid_revision_id": grid_revision_id, "seats_count": seats_count},
    )


def block_preview(payload: dict):
    return _request("POST", "/api/v1/b/block/preview", payload=payload)


def assign_seat(payload: dict):
    return _request("POST", "/api/v1/b/assignments/assign", payload=payload)


def release_seat(payload: dict):
    return _request("POST", "/api/v1/b/assignments/release", payload=payload)


def list_cases():
    return _request("GET", "/api/v1/b/cases")


def get_case(case_id: int):
    return _request("GET", f"/api/v1/b/cases/{case_id}")


def return_case(case_id: int, payload: dict):
    return _request("POST", f"/api/v1/b/cases/{case_id}/return", payload=payload)


def approve_case(case_id: int, payload: dict):
    return _request("POST", f"/api/v1/b/cases/{case_id}/approve", payload=payload)


def get_history(
    entity_type=None,
    entity_id=None,
    search=None,
    page: int = 1,
    page_size: int = 20,
    sort_by: str = "event_id",
    sort_dir: str = "asc",
):
    params = {
        "page": page,
        "page_size": page_size,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
    }
    if entity_type:
        params["entity_type"] = entity_type
    if entity_id:
        params["entity_id"] = entity_id
    if search:
        params["search"] = search
    return _request("GET", "/api/v1/b/history", params=params)


def list_revisions():
    return _request("GET", "/api/v1/b/revisions")


def publish_replacement(order_id: int, payload: dict):
    return _request("POST", f"/api/v1/b/orders/{order_id}/publish-replacement", payload=payload)


def list_c_orders():
    return _request("GET", "/api/v1/c/orders")


def calc_preview_v2(payload: dict):
    return _request("POST", "/api/v1/b/v2/calc/preview", payload=payload)


def preliminary_v2(payload: dict):
    return _request("POST", "/api/v1/b/v2/grids/preliminary", payload=payload)


def publish_v2(payload: dict):
    return _request("POST", "/api/v1/b/v2/grids/publish", payload=payload)


def block_cell_v2(payload: dict):
    return _request("POST", "/api/v1/b/v2/blocks", payload=payload)


def check_continuity_v2(grid_revision_id: int):
    return _request("GET", f"/api/v1/b/v2/continuity/{grid_revision_id}")


def import_preview(payload: dict):
    return _request("POST", "/api/v1/b/import/zones/preview", payload=payload)


def import_confirm(payload: dict):
    return _request("POST", "/api/v1/b/import/zones/confirm", payload=payload)


def import_log(limit: int = 50):
    return _request("GET", "/api/v1/b/import/log", params={"limit": limit})


def download_report_csv(filter_code: str, save_path: str):
    url = f"{API_BASE}/api/v1/b/report.csv"
    if filter_code:
        url += "?" + urlencode({"filter_code": filter_code})
    try:
        with urlopen(Request(url), timeout=10) as resp:
            data = resp.read()
        with open(save_path, "wb") as fp:
            fp.write(data)
        return {"ok": True, "path": save_path, "bytes": len(data)}
    except URLError as e:
        raise ApiError(f"Сервис недоступен: {e.reason}") from e