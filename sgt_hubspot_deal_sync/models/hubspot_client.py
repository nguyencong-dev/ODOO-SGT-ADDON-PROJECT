import requests

class HubSpotError(Exception):
    pass

class HubSpotClient:
    BASE_URL = "https://api.hubapi.com"

    def __init__(self, access_token):
        if not access_token:
            raise HubSpotError("Missing HUBSPOT_ACCESS_TOKEN")
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        })

    def _request(self, method, path, data=None, params=None):
        try:
            response = self.session.request(
                method=method,
                url=f"{self.BASE_URL}{path}",
                json=data,
                params=params,
                timeout=(5, 20),
            )
        except requests.RequestException as exc:
            raise HubSpotError(f"HubSpot connection failed: {exc}") from exc

        if not response.ok:
            raise HubSpotError(
                f"HubSpot API HTTP {response.status_code}: {response.text[:1000]}"
            )
        return response.json() if response.content else {}

    def find_deal_by_reference(self, reference):
        payload = {
            "filterGroups": [{
                "filters": [{
                    "propertyName": "odoo_deal_ref",
                    "operator": "EQ",
                    "value": reference,
                }],
            }],
            "properties": ["odoo_deal_ref"],
            "limit": 2,
        }
        result = self._request(
            "POST", "/crm/v3/objects/deals/search", data=payload,
        )
        deals = result.get("results", [])
        if len(deals) > 1:
            raise HubSpotError(f"Multiple HubSpot Deals found for {reference}")
        return str(deals[0]["id"]) if deals else None

    def create_deal(self, properties):
        result = self._request(
            "POST", "/crm/v3/objects/deals", data={"properties": properties},
        )
        deal_id = result.get("id")
        if not deal_id:
            raise HubSpotError("HubSpot did not return a Deal ID")
        return str(deal_id)

    def update_deal(self, deal_id, properties):
        self._request(
            "PATCH",
            f"/crm/v3/objects/deals/{deal_id}",
            data={"properties": properties},
        )
        return str(deal_id)

    def find_owner_by_email(self, email):
        if not email:
            return None
        result = self._request(
            "GET",
            "/crm/v3/owners/",
            params={"email": email, "limit": 100, "archived": "false"},
        )
        for owner in result.get("results", []):
            if (owner.get("email") or "").lower() == email.lower():
                return str(owner["id"])
        return None

    def associate_contact(self, deal_id, contact_id):
        self._request(
            "PUT",
            (
                f"/crm/v4/objects/deals/{deal_id}"
                f"/associations/default/contacts/{contact_id}"
            ),
        )