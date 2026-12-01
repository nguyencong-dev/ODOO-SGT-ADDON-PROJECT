import base64
import binascii
import io
import logging
import re
from PIL import Image
from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

ALLOWED_MIMETYPES = {
    "image/png": "PNG",
    "image/jpeg": "JPEG",
    "image/webp": "WEBP",
}
MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_IMAGE_WIDTH = 1920
MAX_IMAGE_HEIGHT = 1920

class AttachmentApiController(http.Controller):
    def _json_response(self, data, status=200):
        return request.make_json_response(data, status=status)

    def _validate_api_key(self):
        received_key = request.httprequest.headers.get("X-API-Key")
        expected_key = (request.env["ir.config_parameter"].sudo().get_param("sgt_social_crm.api_key"))
        if not expected_key:
            return False, self._json_response(
                {"success": False, "error": "Attachment API key is not configured"},
                status=500,
            )
        if received_key != expected_key:
            return False, self._json_response(
                {"success": False, "error": "Invalid API key"}, status=401,
            )
        return True, None

    def _sanitize_filename(self, filename):
        filename = filename.strip()
        filename = re.sub(r"[^a-zA-Z0-9._-]", "_", filename)
        return filename[:150]

    def _decode_base64(self, image_base64):
        if "," in image_base64 and image_base64.startswith("data:"):
            image_base64 = image_base64.split(",", 1)[1]
        try:
            return base64.b64decode(image_base64, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("image_base64 is not valid Base64")

    def _process_image(self, image_bytes, mimetype):
        try:
            image = Image.open(io.BytesIO(image_bytes))
            image.load()
        except Exception:
            raise ValueError("Uploaded data is not a valid image")
        expected_format = ALLOWED_MIMETYPES.get(mimetype)
        if image.format != expected_format:
            raise ValueError(f"Image content does not match mimetype {mimetype}")
        if image.width > MAX_IMAGE_WIDTH or image.height > MAX_IMAGE_HEIGHT:
            image.thumbnail((MAX_IMAGE_WIDTH, MAX_IMAGE_HEIGHT))
        output = io.BytesIO()
        if image.format == "JPEG":
            if image.mode not in ("RGB", "L"):
                image = image.convert("RGB")
            image.save(output, format="JPEG", quality=85, optimize=True)
        elif image.format == "PNG":
            image.save(output, format="PNG", optimize=True)
        elif image.format == "WEBP":
            image.save(output, format="WEBP", quality=85)
        result = output.getvalue()
        if len(result) > MAX_FILE_SIZE:
            raise ValueError("Image is still larger than 5 MB after processing")
        return result

    @http.route(
        "/api/crm/deal/attachment", type="http", auth="public",
        methods=["POST"], csrf=False, cors="*",
    )
    def upload_attachment(self, **kwargs):
        valid, response = self._validate_api_key()
        if not valid:
            return response
        data = request.httprequest.get_json(silent=True)
        if not data:
            return self._json_response(
                {"success": False, "error": "Invalid or empty JSON body"}, status=400,
            )
        lead_id = data.get("lead_id")
        filename = data.get("filename")
        mimetype = data.get("mimetype")
        image_base64 = data.get("image_base64")
        if not lead_id:
            return self._json_response(
                {"success": False, "error": "lead_id is required"}, status=400,
            )
        if not filename:
            return self._json_response(
                {"success": False, "error": "filename is required"}, status=400,
            )
        if not mimetype:
            return self._json_response(
                {"success": False, "error": "mimetype is required"}, status=400,
            )
        if not image_base64:
            return self._json_response(
                {"success": False, "error": "image_base64 is required"}, status=400,
            )
        if mimetype not in ALLOWED_MIMETYPES:
            return self._json_response(
                {
                    "success": False,
                    "error": (
                        "Only image/png, image/jpeg "
                        "and image/webp are allowed"
                    ),
                },
                status=400,
            )
        try:
            lead_id = int(lead_id)
        except (TypeError, ValueError):
            return self._json_response(
                {"success": False, "error": "lead_id must be an integer"}, status=400,
            )
        lead = request.env["crm.lead"].sudo().browse(lead_id)
        if not lead.exists():
            return self._json_response(
                {"success": False, "error": "CRM Deal does not exist"}, status=404,
            )
        try:
            image_bytes = self._decode_base64(image_base64)
        except ValueError as e:
            return self._json_response(
                {"success": False, "error": str(e)}, status=400,
            )
        if len(image_bytes) > MAX_FILE_SIZE:
            _logger.info(
                "Large image received: %s bytes. "
                "Attempting resize/compression.",
                len(image_bytes),
            )
        try:
            image_bytes = self._process_image(image_bytes, mimetype)
        except ValueError as e:
            return self._json_response(
                {"success": False, "error": str(e)}, status=400,
            )
        filename = self._sanitize_filename(filename)
        try:
            attachment = request.env["ir.attachment"].sudo().create({
                "name": filename,
                "datas": base64.b64encode(image_bytes),
                "mimetype": mimetype,
                "res_model": "crm.lead",
                "res_id": lead.id,
            })
            _logger.info(
                "Attachment %s uploaded to CRM Deal %s", attachment.id, lead.id,
            )
            return self._json_response(
                {
                    "success": True,
                    "lead_id": lead.id,
                    "attachment_id": attachment.id,
                    "filename": attachment.name,
                    "mimetype": attachment.mimetype,
                    "size": len(image_bytes),
                },
                status=201,
            )
        except Exception as e:
            _logger.exception("Failed to create attachment")
            return self._json_response(
                {"success": False, "error": str(e)}, status=500,
            )