from dataclasses import dataclass


class GatewayError(Exception):
    pass


@dataclass
class WebhookEvent:
    reference: str  
    status: str  
    amount: int  
    provider_reference: str = ""


class BaseGateway:
    name = ""

    def create_checkout(self, funding) -> str:
        raise NotImplementedError

    def is_valid_webhook(self, headers, body: bytes) -> bool:
        raise NotImplementedError

    def parse_webhook(self, body: bytes) -> WebhookEvent:
        raise NotImplementedError
