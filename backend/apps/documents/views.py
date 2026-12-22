from django.http import HttpResponse
from django.utils.http import content_disposition_header

from .kp import build_kp

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def docx_response(data: bytes, filename: str) -> HttpResponse:
    response = HttpResponse(data, content_type=DOCX)
    response["Content-Disposition"] = content_disposition_header(True, filename)
    return response


def kp_response(estimates, filename: str) -> HttpResponse:
    return docx_response(build_kp(estimates), filename)
