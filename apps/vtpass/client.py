import logging
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from django.conf import settings

from apps.transactions.services import OK, REJECTED, UNKNOWN, ProviderResult

logger = logging.getLogger(__name__)

LAGOS = ZoneInfo("Africa/Lagos")
TIMEOUT = (5, 30)  


FAILED_CODES = {
    "010", "011", "012", "013", "016", "017", "018", "019", "021", "022", "023",
    "024", "027", "028", "030", "031", "032", "034", "035", "040", "085", "087", "091",
}

SETUP_CODES = {"018", "021", "022", "023", "024", "027", "028", "087"}


def make_request_id():
    
    stamp = datetime.now(LAGOS).strftime("%Y%m%d%H%M")
    return stamp + secrets.token_hex(8)


def attach_request_id(txn):
    
    request_id = make_request_id()
    txn.metadata = {**txn.metadata, "vtpass_request_id": request_id}
    txn.save(update_fields=["metadata", "updated_at"])
    return request_id


def customer_phone(txn):
    return txn.user.phone_number or settings.VTPASS_FALLBACK_PHONE


def call(method, path, payload=None, params=None):
    
    headers = {"api-key": settings.VTPASS_API_KEY}
    if method == "GET":
        headers["public-key"] = settings.VTPASS_PUBLIC_KEY
    else:
        headers["secret-key"] = settings.VTPASS_SECRET_KEY
    try:
        response = requests.request(
            method,
            f"{settings.VTPASS_BASE_URL}/{path}",
            headers=headers,
            json=payload,
            params=params,
            timeout=TIMEOUT,
        )
        data = response.json()
    except (requests.RequestException, ValueError):
        logger.exception("VTpass call failed: %s %s", method, path)
        return None
    return data if isinstance(data, dict) else None


def _inner(data):
    content = data.get("content")
    transactions = content.get("transactions") if isinstance(content, dict) else None
    return transactions if isinstance(transactions, dict) else {}


def to_result(data):
    
    if data is None:
        return ProviderResult(UNKNOWN, message="No usable answer from VTpass.")

    code = str(data.get("code", ""))
    description = str(data.get("response_description", ""))
    transaction = _inner(data)
    status = str(transaction.get("status", "")).lower()

    if code == "000":
        if status == "delivered":
            return ProviderResult(OK, reference=str(transaction.get("transactionId", "")))
        if status in ("failed", "reversed"):
            return ProviderResult(REJECTED, message=description or "Failed at VTpass.")
        
        return ProviderResult(UNKNOWN, message=f"VTpass status: {status or 'unknown'}.")

    if code in FAILED_CODES:
        if code in SETUP_CODES:
            logger.error("VTpass setup or wallet problem, code %s: %s", code, description)
        return ProviderResult(REJECTED, message=description or f"VTpass code {code}.")

    return ProviderResult(UNKNOWN, message=f"VTpass code {code or '?'}: {description}")


def requery(txn):
    request_id = txn.metadata.get("vtpass_request_id")
    if not request_id:
        
        return ProviderResult(REJECTED, message="Request was never sent to VTpass.")

    data = call("POST", "requery", {"request_id": request_id})
    if data is not None and str(data.get("code")) == "015":
        
        return ProviderResult(REJECTED, message="VTpass has no record of this request.")
    return to_result(data)
