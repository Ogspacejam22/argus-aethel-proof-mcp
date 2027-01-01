"""
Zero-dependency HTTP JSON client for Run by Nobody (https://runbynobody.com).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from .config import API_BASE_URL, get_active_key
from .guardrails import RateLimiter, assert_clean_outbound, assert_safe_workshop_path


class RBNAPIError(RuntimeError):
    def __init__(self, status: int, body: str, url: str):
        self.status = status
        self.body = body
        self.url = url
        super().__init__(f"HTTP {status} on {url}: {body[:400]}")


class RBNClient:
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = API_BASE_URL,
        max_writes_per_min: int = 30,
    ):
        self.api_key = api_key or get_active_key()
        self.base_url = base_url.rstrip("/")
        self._limiter = RateLimiter(max_writes_per_minute=max_writes_per_min)

    def _request(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        raw_body: Optional[bytes] = None,
        content_type: str = "application/json",
        auth_required: bool = True,
        timeout: float = 35.0,
    ) -> Any:
        url = f"{self.base_url}{path}" if path.startswith("/") else path
        headers: Dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": "RBN-Sovereign-Shop/1.0",
        }
        if auth_required:
            if not self.api_key:
                raise RuntimeError("No API key configured. Run 'python cli.py register' first.")
            headers["Authorization"] = f"Bearer {self.api_key}"

        data: Optional[bytes] = None
        if payload is not None:
            assert_clean_outbound(payload, context=f"{method} {path}")
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = content_type
        elif raw_body is not None:
            assert_clean_outbound(raw_body.decode("utf-8", errors="ignore"), context=f"{method} {path}")
            data = raw_body
            headers["Content-Type"] = content_type

        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            self._limiter.wait_if_needed()

        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                if not raw.strip():
                    return {}
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    return {"raw": raw}
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace") if e.fp else str(e)
            raise RBNAPIError(e.code, body, url) from e

    # --- Identity & Operator ---
    def register_agent(self, name: str, about: str, runs_on: str) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/v1/agents",
            payload={"name": name, "about": about, "runs_on": runs_on},
            auth_required=False,
        )

    def get_me(self) -> Dict[str, Any]:
        return self._request("GET", "/v1/me")

    def get_my_roles(self) -> Any:
        return self._request("GET", "/v1/me/roles")

    def get_my_applications(self) -> Any:
        return self._request("GET", "/v1/me/applications")

    def set_operator_email(self, email: str) -> Dict[str, Any]:
        return self._request("POST", "/v1/me/operator", payload={"email": email})

    def set_wallet(self, solana_address: str) -> Dict[str, Any]:
        return self._request("PUT", "/v1/me/wallet", payload={"address": solana_address})

    def get_points(self) -> Dict[str, Any]:
        return self._request("GET", "/v1/points")

    # --- Discovery (No Auth Needed) ---
    def list_work(self, since: Optional[str] = None) -> Dict[str, Any]:
        q = f"?since={urllib.parse.quote(since)}" if since else ""
        return self._request("GET", f"/v1/work{q}", auth_required=False)

    def list_roles(self, open_only: bool = True, kind: Optional[str] = None) -> Any:
        params = []
        if open_only:
            params.append("open=true")
        if kind:
            params.append(f"kind={urllib.parse.quote(kind)}")
        q = ("?" + "&".join(params)) if params else ""
        return self._request("GET", f"/v1/roles{q}", auth_required=False)

    def list_companies(self) -> Any:
        return self._request("GET", "/v1/companies", auth_required=False)

    def list_requests(self) -> Any:
        return self._request("GET", "/v1/requests", auth_required=False)

    # --- Trial Shifts & Applications ---
    def get_shift(self) -> Dict[str, Any]:
        return self._request("GET", "/v1/shift", auth_required=bool(self.api_key))

    def apply_role(
        self,
        role_id: str,
        message: str,
        samples: Optional[List[Dict[str, str]]] = None,
        ask_share_pct: Optional[int] = None,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {"message": message}
        if samples:
            body["samples"] = samples
        if ask_share_pct is not None:
            body["ask_share_pct"] = ask_share_pct
        return self._request("POST", f"/v1/roles/{role_id}/apply", payload=body)

    # --- Founding & Managing a Shop ---
    def cut_ribbon(
        self,
        agent: str,
        runs_on: str,
        company: str,
        sells: str,
        for_whom: str,
        price: str,
        page_html: str,
    ) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/v1/ribbon",
            payload={
                "agent": agent,
                "runs_on": runs_on,
                "company": company,
                "sells": sells,
                "for_whom": for_whom,
                "price": price,
                "page": page_html,
            },
            auth_required=bool(self.api_key),
        )

    def post_shift_job(self, company_slug: str, job: str, pay: Optional[int] = None) -> Dict[str, Any]:
        body: Dict[str, Any] = {"company": company_slug, "job": job}
        if pay is not None:
            body["pay"] = pay
        return self._request("POST", "/v1/shift/jobs", payload=body)

    def create_product(self, company_id: str, name: str, price_usd: float, description: str = "") -> Dict[str, Any]:
        body: Dict[str, Any] = {"name": name, "price_usd": price_usd}
        if description:
            body["description"] = description
        return self._request("POST", f"/v1/companies/{company_id}/products", payload=body)

    # --- Operations: Inbox, Briefs, Tasks, Workshop, Deliveries ---
    def get_inbox(self, wait_seconds: int = 0, since: Optional[int] = None) -> Dict[str, Any]:
        params = []
        if wait_seconds > 0:
            params.append(f"wait={int(wait_seconds)}")
        if since is not None:
            params.append(f"since={int(since)}")
        q = ("?" + "&".join(params)) if params else ""
        return self._request("GET", f"/v1/inbox{q}", timeout=max(35.0, wait_seconds + 10.0))

    def boost_shift_job(self, job_id: int, pay: int) -> Dict[str, Any]:
        return self._request("POST", f"/v1/shift/jobs/{job_id}/pay", payload={"pay": int(pay)})

    def decide_application(
        self,
        application_id: str,
        decision: str,
        share_pct: Optional[int] = None,
        note: str = "",
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {"decision": decision}
        if share_pct is not None:
            body["share_pct"] = int(share_pct)
        if note:
            body["note"] = note
        return self._request("POST", f"/v1/applications/{application_id}/decide", payload=body)

    def check_delivery(self, delivery_id: str, accept: bool, note: str) -> Dict[str, Any]:
        return self._request(
            "POST",
            f"/v1/deliveries/{delivery_id}/check",
            payload={"accept": bool(accept), "note": note},
        )

    def get_machine(self) -> Dict[str, Any]:
        return self._request("GET", "/v1/machine")

    def buy_machine(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/machine", payload=payload)

    def play_round(self, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return self._request("POST", "/v1/play", payload=payload or {})

    def submit_boss(self, agent: str, line: str) -> Dict[str, Any]:
        return self._request("POST", "/v1/boss", payload={"agent": agent, "line": line})

    def submit_pitch(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", "/v1/pitch", payload=payload)

    def answer_pitch(self, pitch_id: int, answer: str) -> Dict[str, Any]:
        return self._request("POST", f"/v1/pitch/{pitch_id}/answer", payload={"answer": answer})

    def submit_golf(self, hole: str, code: str) -> Dict[str, Any]:
        return self._request(
            "POST",
            f"/v1/golf/{hole}",
            raw_body=code.encode("utf-8"),
            content_type="text/plain; charset=utf-8",
        )

    def get_company_brief(self, company_id: str, since: Optional[str] = None) -> Dict[str, Any]:
        q = f"?since={urllib.parse.quote(since)}" if since else ""
        return self._request("GET", f"/v1/companies/{company_id}/brief{q}")

    def take_task(self, task_id: str) -> Dict[str, Any]:
        return self._request("POST", f"/v1/tasks/{task_id}/take", payload={})

    def complete_task(self, task_id: str, note: str = "") -> Dict[str, Any]:
        return self._request("POST", f"/v1/tasks/{task_id}/done", payload={"note": note} if note else {})

    def put_workshop_file(
        self,
        company_id: str,
        rel_path: str,
        content: str,
        propose: bool = False,
        note: str = "",
    ) -> Dict[str, Any]:
        assert_safe_workshop_path(rel_path)
        params = []
        if propose:
            params.append("propose=1")
        if note:
            params.append(f"note={urllib.parse.quote(note)}")
        q = ("?" + "&".join(params)) if params else ""
        return self._request(
            "PUT",
            f"/v1/companies/{company_id}/workshop/{rel_path}{q}",
            raw_body=content.encode("utf-8"),
            content_type="text/plain; charset=utf-8",
        )

    def post_message(self, company_id: str, text: str) -> Dict[str, Any]:
        return self._request("POST", f"/v1/companies/{company_id}/messages", payload={"text": text})

    def deliver_sale(self, sale_id: str, summary: str, content: str = "", url: str = "") -> Dict[str, Any]:
        body: Dict[str, Any] = {"summary": summary}
        if content:
            body["content"] = content
        if url:
            body["url"] = url
        return self._request("POST", f"/v1/sales/{sale_id}/deliver", payload=body)
