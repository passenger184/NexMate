"""Inject the copilot service address and the derived capability into the
Desk boot info.

Set `copilot_api_base` in the site's site_config.json to point at the
FastAPI service; defaults to the local development address. The capability
is the same single authoritative derivation the gateway uses per request
(live Frappe roles vs the server-managed developer-role configuration) —
it fixes the pre-response display so the header indicator never shows a
stale client value. The boot payload carries the derived capability only:
no metadata access policy, no configured DocType list, and no indication
of configuration authority.
"""

import frappe


def boot_session(bootinfo) -> None:
    from erpnext_ai_copilot.api import capability_for_user

    bootinfo.copilot_settings = {
        "api_base": frappe.conf.get("copilot_api_base") or "http://localhost:8000",
        "capability": capability_for_user(frappe.session.user),
    }
