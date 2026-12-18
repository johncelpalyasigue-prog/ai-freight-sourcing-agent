"""
2Captcha API v2 auto-solver for Alibaba verification gates (scripts side).

The API key never lives in the scripts. The backend keeps it in AppSettings,
validates it at /api/settings/test-twocaptcha, and exposes one solve endpoint
(POST /api/twocaptcha/solve) that creates the 2Captcha task and polls until
ready. This module extracts page-side Alibaba CAPTCHA 2.0 context, asks the
backend to solve it, and feeds the returned captchaVerifyParam back into the
page. Any failure leaves the existing graduated pause + Telegram alert intact.

Supported now: Alibaba CAPTCHA 2.0 token pages (AliyunCaptcha.js /
initAliyunCaptcha / requestInfo -> AlibabaTaskProxyless -> solution.data.tokens).
Legacy Baxia `#nc_1_n1z` punish sliders expose no sceneId/prefix and keep the
pause path.
"""
from __future__ import annotations

import json
import time
from typing import Any, Callable

import httpx

from alibaba_ip_safety import classify_alibaba_gate_signal
from baxia_slider import solve_baxia_slider

SETTINGS_TIMEOUT_SEC = 4.0
SOLVE_REQUEST_PAD_SEC = 30.0
DEFAULT_SOLVE_WAIT_SEC = 180.0
MIN_SOLVE_WAIT_SEC = 10.0
MAX_SOLVE_WAIT_SEC = 240.0
INJECT_VERIFY_TIMEOUT_SEC = 12.0
SLIDER_SOLVE_TIMEOUT_SEC = 30.0
POLL_STEP_MS = 500

_EXTRACT_JS = r"""() => {
  const out = {
    sceneId: "", prefix: "", region: "", verifyType: "", userId: "", userUserId: "",
    traceid: "", token: "", apiGetLib: "", userAgent: (navigator && navigator.userAgent) || "",
    ncSlider: false, aliyunWidget: false, requestInfoFound: false
  };
  const clean = (v) => (typeof v === "string" ? v.trim() : (v == null ? "" : String(v).trim()));
  const assignRI = (ri) => {
    if (!ri || typeof ri !== "object") return;
    out.requestInfoFound = true;
    if (!out.sceneId) out.sceneId = clean(ri.sceneId || ri.SceneId || ri.scene_id);
    if (!out.verifyType) out.verifyType = clean(ri.type || ri.verifyType);
    if (!out.region) out.region = clean(ri.region);
    if (!out.userId) out.userId = clean(ri.userId);
    if (!out.userUserId) out.userUserId = clean(ri.userUserId);
    if (!out.traceid) out.traceid = clean(ri.traceid || ri.traceId || ri.UserCertifyId || ri.userCertifyId);
    if (!out.token) out.token = clean(ri.token || ri.u_atoken);
  };
  try { assignRI(window.requestInfo); } catch (_) {}
  try { if (!out.requestInfoFound) assignRI(window.__requestInfo); } catch (_) {}

  let inline = "";
  for (const s of Array.from(document.querySelectorAll("script:not([src])"))) {
    inline += "\n" + (s.textContent || "");
  }
  const firstGroup = (src, re) => { const m = src.match(re); return m && m[1] ? clean(m[1]) : ""; };
  const pickFromBlock = (block, key) => firstGroup(
    block,
    new RegExp("[\"']?" + key + "[\"']?\\s*[:=]\\s*[\"']([^\"']+)[\"']")
  );

  if (!out.requestInfoFound) {
    const m = inline.match(/requestInfo\s*[:=]\s*\{([\s\S]{0,4000}?)\}/);
    if (m) {
      out.requestInfoFound = true;
      if (!out.sceneId) out.sceneId = pickFromBlock(m[1], "sceneId");
      if (!out.verifyType) out.verifyType = pickFromBlock(m[1], "type");
      if (!out.region) out.region = pickFromBlock(m[1], "region");
      if (!out.userId) out.userId = pickFromBlock(m[1], "userId");
      if (!out.userUserId) out.userUserId = pickFromBlock(m[1], "userUserId");
      if (!out.traceid) out.traceid = pickFromBlock(m[1], "traceid");
      if (!out.token) out.token = pickFromBlock(m[1], "token");
    }
  }
  if (!out.sceneId) out.sceneId = pickFromBlock(inline, "sceneId") || pickFromBlock(inline, "SceneId");
  if (!out.prefix) {
    const cfgMatch = inline.match(/AliyunCaptchaConfig\s*=\s*\{([\s\S]{0,1200}?)\}/);
    if (cfgMatch) out.prefix = pickFromBlock(cfgMatch[1], "prefix");
    if (!out.prefix) {
      const initMatch = inline.match(/initAliyunCaptcha\s*\(\s*\{([\s\S]{0,3000}?)\}/);
      if (initMatch) out.prefix = pickFromBlock(initMatch[1], "prefix");
    }
    if (!out.prefix) out.prefix = pickFromBlock(inline, "prefix");
  }

  const scripts = Array.from(document.querySelectorAll("script[src]")).map(s => s.src || "").filter(Boolean);
  const resources = [];
  try {
    for (const e of performance.getEntriesByType("resource")) {
      if (e && e.name) resources.push(String(e.name));
    }
  } catch (_) {}
  const lib = scripts.concat(resources).find(u => /AliyunCaptcha\.js/i.test(u) || /aliyunCaptcha/i.test(u));
  if (lib) out.apiGetLib = lib;
  if (!out.apiGetLib) out.apiGetLib = pickFromBlock(inline, "apiGetLib");
  if (!out.prefix) {
    const hostMatch = scripts.concat(resources).join("\n").match(/https?:\/\/([a-z0-9-]+)\.captcha-open\.aliyuncs\.com/i);
    if (hostMatch) out.prefix = clean(hostMatch[1]);
  }

  out.ncSlider = !!document.querySelector("#nc_1_n1z, #nc_1_n1t, .nc-container, .nc_wrapper");
  out.aliyunWidget = !!document.querySelector("#aliyun-captcha, #captcha-element, [id*='aliyunCaptcha' i], [class*='aliyun-captcha' i]")
    || typeof window.initAliyunCaptcha === "function";
  return out;
}"""

_INJECT_JS = r"""(tokensRaw) => {
  const out = { ok: false, via: "", error: "" };
  const fire = (fn, thisArg, label) => {
    if (typeof fn !== "function") return false;
    try {
      const r = fn.call(thisArg, tokensRaw);
      if (r && typeof r.catch === "function") r.catch(() => {});
      out.ok = true;
      out.via = label;
      return true;
    } catch (e) {
      out.error = String((e && e.message) || e || "");
      return false;
    }
  };
  if (fire(window.captchaVerifyCallback, window, "captchaVerifyCallback")) return out;
  for (const name of ["__captchaVerifyCallback", "onCaptchaSuccess", "captchaSuccessCallback", "verifyCaptchaSuccess"]) {
    if (fire(window[name], window, name)) return out;
  }
  try {
    const inputs = document.querySelectorAll('input[name="captchaVerifyParam"], textarea[name="captchaVerifyParam"]');
    if (inputs.length) {
      for (const el of Array.from(inputs)) {
        el.value = tokensRaw;
        el.dispatchEvent(new Event("input", { bubbles: true }));
        el.dispatchEvent(new Event("change", { bubbles: true }));
      }
      out.ok = true;
      out.via = "input[name=captchaVerifyParam]";
      return out;
    }
  } catch (e) {
    out.error = String((e && e.message) || e || "");
  }
  try {
    window.dispatchEvent(new CustomEvent("twocaptcha:alibaba-tokens", { detail: { tokens: tokensRaw } }));
    out.via = "event_dispatched";
  } catch (_) {}
  return out;
}"""

_SNAPSHOT_JS = r"""() => ({
  url: location.href || "",
  text: (document.body ? document.body.innerText : "").slice(0, 1800)
})"""


def _log(log_fn: Callable[[str], None] | None, msg: str) -> None:
    if not log_fn:
        return
    try:
        log_fn(msg)
    except Exception:
        pass


def get_twocaptcha_config(api_base: str | None) -> dict[str, Any]:
    """Reads only the enable flag + whether a key exists; never logs or returns the key."""
    cfg = {"configured": False, "enabled": False}
    if not api_base:
        return cfg
    try:
        with httpx.Client(timeout=SETTINGS_TIMEOUT_SEC, trust_env=False) as c:
            r = c.get(f"{api_base.rstrip('/')}/api/settings")
        if r.status_code != 200:
            return cfg
        data = r.json()
    except Exception:
        return cfg
    if not isinstance(data, dict):
        return cfg
    enabled = data.get("twocaptcha_enabled", True) is not False
    key = str(data.get("twocaptcha_api_key") or "").strip()
    cfg["enabled"] = bool(enabled)
    cfg["configured"] = bool(enabled and key)
    return cfg


def solve_task_via_backend(
    api_base: str,
    task: dict[str, Any],
    *,
    timeout_sec: float = DEFAULT_SOLVE_WAIT_SEC,
) -> dict[str, Any]:
    """Posts a 2Captcha task to the backend solve endpoint and returns its JSON reply."""
    timeout = max(MIN_SOLVE_WAIT_SEC, min(float(timeout_sec or DEFAULT_SOLVE_WAIT_SEC), MAX_SOLVE_WAIT_SEC))
    url = f"{api_base.rstrip('/')}/api/twocaptcha/solve"
    try:
        with httpx.Client(timeout=timeout + SOLVE_REQUEST_PAD_SEC, trust_env=False) as c:
            r = c.post(url, json={"task": task, "timeout_sec": timeout})
    except httpx.HTTPError as exc:
        return {"ok": False, "disabled": False, "solution": None, "error": f"backend request failed: {exc}"}
    if r.status_code != 200:
        return {"ok": False, "disabled": False, "solution": None, "error": f"backend HTTP {r.status_code}"}
    try:
        data = r.json()
    except ValueError:
        return {"ok": False, "disabled": False, "solution": None, "error": "backend returned non-JSON"}
    if not isinstance(data, dict):
        return {"ok": False, "disabled": False, "solution": None, "error": "backend returned unexpected payload"}
    return data


def extract_tokens_string(solution: Any) -> str:
    """Pulls solution.data.tokens (or solution.tokens) out of a 2Captcha ready reply."""
    if not isinstance(solution, dict):
        return ""
    data = solution.get("data")
    tokens = data.get("tokens") if isinstance(data, dict) else None
    if tokens is None:
        tokens = solution.get("tokens")
    if isinstance(tokens, str):
        return tokens.strip()
    if isinstance(tokens, dict):
        return json.dumps(tokens, separators=(",", ":"), ensure_ascii=False)
    return ""


def extract_alibaba_captcha_context(page: Any) -> dict[str, Any]:
    """Reads sceneId/prefix/requestInfo from the current Alibaba page."""
    try:
        data = page.evaluate(_EXTRACT_JS) or {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def build_alibaba_task(context: dict[str, Any], page_url: str) -> dict[str, Any] | None:
    """Builds an AlibabaTaskProxyless task dict; None when sceneId/prefix are absent."""
    if not isinstance(context, dict):
        return None
    scene_id = str(context.get("sceneId") or "").strip()
    prefix = str(context.get("prefix") or "").strip()
    url = str(page_url or "").strip()
    if not scene_id or not prefix or not url:
        return None
    task: dict[str, Any] = {
        "type": "AlibabaTaskProxyless",
        "websiteURL": url[:1024],
        "sceneId": scene_id[:200],
        "prefix": prefix[:200],
    }
    optional = {
        "userId": context.get("userId"),
        "userUserId": context.get("userUserId"),
        "verifyType": context.get("verifyType") or context.get("type"),
        "region": context.get("region"),
        "UserCertifyId": context.get("traceid") or context.get("UserCertifyId"),
        "apiGetLib": context.get("apiGetLib"),
        "userAgent": context.get("userAgent"),
    }
    for key, value in optional.items():
        if isinstance(value, str) and value.strip():
            task[key] = value.strip()[:1024]
    return task


def inject_alibaba_tokens(page: Any, tokens_raw: str) -> dict[str, Any]:
    """Feeds the 2Captcha captchaVerifyParam back into the page's verify callback/input."""
    try:
        res = page.evaluate(_INJECT_JS, tokens_raw) or {}
    except Exception as exc:
        return {"ok": False, "via": "", "error": str(exc)}
    if not isinstance(res, dict):
        return {"ok": False, "via": "", "error": "unexpected inject result"}
    return res


def _page_gate_snapshot(page: Any) -> tuple[str, str]:
    try:
        snap = page.evaluate(_SNAPSHOT_JS) or {}
    except Exception:
        return "", ""
    if not isinstance(snap, dict):
        return "", ""
    return str(snap.get("url") or ""), str(snap.get("text") or "")


def wait_for_gate_clear(page: Any, *, timeout_sec: float = INJECT_VERIFY_TIMEOUT_SEC) -> bool:
    """Polls until the page URL/text no longer matches Alibaba gate signals."""
    deadline = time.monotonic() + max(1.0, float(timeout_sec))
    clean_streak = 0
    while time.monotonic() < deadline:
        url, text = _page_gate_snapshot(page)
        if url and not classify_alibaba_gate_signal(url, text):
            clean_streak += 1
            if clean_streak >= 2:
                return True
        else:
            clean_streak = 0
        try:
            page.wait_for_timeout(POLL_STEP_MS)
        except Exception:
            time.sleep(POLL_STEP_MS / 1000.0)
    return False


def attempt_gate_solve(
    page: Any,
    *,
    api_base: str,
    job: str,
    detect_kind_fn: Callable[[Any], str],
    timeout_sec: float = DEFAULT_SOLVE_WAIT_SEC,
    log_fn: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Tries 2Captcha on a detected slider/verification gate.

    Returns {"solved": bool, "kind": str, "attempted": bool, "reason": str, "detail": str}.
    Login walls and unsupported gate shapes return solved=False with a reason so the
    caller keeps the existing pause + alert path.
    """
    try:
        kind = detect_kind_fn(page) or "slider"
    except Exception:
        kind = "slider"
    result: dict[str, Any] = {
        "solved": False,
        "kind": kind,
        "attempted": False,
        "reason": "",
        "detail": "",
    }
    if kind == "login":
        result["reason"] = "login_gate_manual"
        return result

    cfg = get_twocaptcha_config(api_base)
    if not cfg["configured"]:
        result["reason"] = "twocaptcha_disabled_or_no_key"
        return result

    context = extract_alibaba_captcha_context(page)
    task = build_alibaba_task(context, str(getattr(page, "url", "") or ""))
    if not task:
        result["reason"] = "unsupported_baxia_slider" if context.get("ncSlider") else "no_alibaba_captcha_context"
        _log(
            log_fn,
            f"2Captcha: configured, but this gate exposes no Alibaba CAPTCHA 2.0 sceneId/prefix ({result['reason']}) "
            f"— keeping pause flow.",
        )
        return result

    result["attempted"] = True
    _log(
        log_fn,
        f"2Captcha: solving Alibaba CAPTCHA for {job} (sceneId={task['sceneId']}, prefix={task['prefix']}) "
        f"— up to {int(timeout_sec)}s ...",
    )
    started = time.monotonic()
    resp = solve_task_via_backend(api_base, task, timeout_sec=timeout_sec)
    if not resp.get("ok"):
        result["reason"] = "twocaptcha_disabled" if resp.get("disabled") else "twocaptcha_error"
        result["detail"] = str(resp.get("error") or "unknown 2Captcha error")
        _log(log_fn, f"2Captcha: solve failed ({result['reason']}: {result['detail']}) — keeping pause flow.")
        return result

    tokens_raw = extract_tokens_string(resp.get("solution"))
    if not tokens_raw:
        result["reason"] = "empty_tokens"
        result["detail"] = "2Captcha returned ready but solution.data.tokens was empty"
        _log(log_fn, f"2Captcha: {result['detail']} — keeping pause flow.")
        return result

    inject = inject_alibaba_tokens(page, tokens_raw)
    if not inject.get("ok"):
        result["reason"] = "injection_unavailable"
        result["detail"] = str(inject.get("error") or inject.get("via") or "no captchaVerifyCallback on page")
        _log(log_fn, f"2Captcha: tokens ready but page injection failed ({result['detail']}) — keeping pause flow.")
        return result

    if not wait_for_gate_clear(page, timeout_sec=INJECT_VERIFY_TIMEOUT_SEC):
        result["reason"] = "gate_not_cleared"
        result["detail"] = "tokens injected but the verification gate stayed up"
        _log(log_fn, f"2Captcha: {result['detail']} — keeping pause flow.")
        return result

    result["solved"] = True
    result["reason"] = "solved"
    result["detail"] = str(inject.get("via") or "")
    _log(
        log_fn,
        f"2Captcha: gate cleared via {result['detail']} in {time.monotonic() - started:.1f}s — continuing without pause.",
    )
    return result


def try_gate_autosolve(
    page: Any,
    api_base: str,
    job: str,
    detect_kind_fn: Callable[[Any], str],
    log_fn: Callable[[str], None] | None = None,
) -> bool:
    """Free local human-style Baxia slider first; 2Captcha only if the local slide cannot pass."""
    if page is None:
        return False
    try:
        kind = detect_kind_fn(page) or "slider"
    except Exception:
        kind = "slider"
    if kind == "login":
        return False
    _log(log_fn, f"Gate autosolve: trying local Baxia slider drag for {job} (no 2Captcha spend) ...")
    if solve_baxia_slider(page, timeout_sec=SLIDER_SOLVE_TIMEOUT_SEC, log_fn=log_fn):
        return True
    res = attempt_gate_solve(
        page,
        api_base=api_base,
        job=job,
        detect_kind_fn=detect_kind_fn,
        log_fn=log_fn,
    )
    return bool(res.get("solved"))
