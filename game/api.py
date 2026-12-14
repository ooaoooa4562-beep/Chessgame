"""The same domain errors and validation are used by HTTP and Channels."""

import json
import uuid
from functools import wraps

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def need(condition, message, status=400):
    if not condition:
        raise Problem(message, status)


def number(data, key, default, minimum, maximum):
    value = data.get(key, default)
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 8:
        value = int(value)
    need(type(value) is int and minimum <= value <= maximum, "Неверное значение поля " + key)
    return value


def identifier(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        raise Problem("Неверный код") from None


def text_field(data, key, limit, required=True):
    value = data.get(key, "")
    need(
        isinstance(value, str)
        and len(value) <= limit
        and "\x00" not in value
        and not any(0xD800 <= ord(c) <= 0xDFFF for c in value),
        "Проверьте поле " + key,
    )
    value = value.strip()
    need(not required or bool(value), "Заполните поле " + key)
    return value


def body(request):
    try:
        data = json.loads(request.body)
    except RequestDataTooBig:
        raise Problem("Слишком много данных", 413) from None
    except (ValueError, UnicodeError, RecursionError):
        raise Problem("Некорректный JSON") from None
    need(isinstance(data, dict), "Ожидается объект JSON")
    return data


def endpoint(method="GET", *, auth=True):
    def wrap(func):
        @require_http_methods(method.split())
        @wraps(func)
        def dispatch(request, **kwargs):
            try:
                uid = request.session.get("player")
                need(not auth or uid, "Сначала войдите", 401)
                data = body(request) if request.method == "POST" else request.GET
                result = func(request, uid, data, **kwargs)
                return (
                    JsonResponse(
                        result, json_dumps_params={"ensure_ascii": False, "separators": (",", ":")}
                    )
                    if isinstance(result, dict)
                    else result
                )
            except Problem as exc:
                return JsonResponse({"error": str(exc)}, status=exc.status)

        return dispatch

    return wrap
