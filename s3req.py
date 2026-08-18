"""Minimal SigV4 S3 client (standard library only).

Deliberately dependency-free so the behaviour observed cannot be attributed to
an SDK. Configure with environment variables:

    S3_HOST    endpoint host, e.g. s3.example.com or
               bucket.s3.eu-central-1.amazonaws.com
    S3_REGION  signing region, default eu-central-1
    AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
"""
import datetime
import hashlib
import hmac
import os
import urllib.error
import urllib.parse
import urllib.request

SERVICE = "s3"


class CaseInsensitiveHeaders(dict):
    def get(self, key, default=None):
        for k, v in self.items():
            if k.lower() == key.lower():
                return v
        return default


def _sign(key, msg):
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def _signing_key(secret, datestamp, region):
    key = _sign(("AWS4" + secret).encode(), datestamp)
    key = _sign(key, region)
    key = _sign(key, SERVICE)
    return _sign(key, "aws4_request")


def request(method, path, query=None, headers=None, body=b""):
    host = os.environ["S3_HOST"]
    region = os.environ.get("S3_REGION", "eu-central-1")
    access_key = os.environ["AWS_ACCESS_KEY_ID"]
    secret_key = os.environ["AWS_SECRET_ACCESS_KEY"]

    query = query or {}
    headers = dict(headers or {})
    now = datetime.datetime.now(datetime.timezone.utc)
    amzdate = now.strftime("%Y%m%dT%H%M%SZ")
    datestamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body).hexdigest()
    headers.update({"host": host, "x-amz-date": amzdate,
                    "x-amz-content-sha256": payload_hash})

    canonical_qs = "&".join(
        f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(str(v), safe='-_.~')}"
        for k, v in sorted(query.items()))
    lowered = {k.lower(): str(v).strip() for k, v in headers.items()}
    signed_headers = ";".join(sorted(lowered))
    canonical_headers = "".join(f"{k}:{lowered[k]}\n" for k in sorted(lowered))
    canonical_path = urllib.parse.quote(path, safe="/~")
    canonical_request = (f"{method}\n{canonical_path}\n{canonical_qs}\n"
                         f"{canonical_headers}\n{signed_headers}\n{payload_hash}")

    scope = f"{datestamp}/{region}/{SERVICE}/aws4_request"
    string_to_sign = (f"AWS4-HMAC-SHA256\n{amzdate}\n{scope}\n"
                      f"{hashlib.sha256(canonical_request.encode()).hexdigest()}")
    signature = hmac.new(_signing_key(secret_key, datestamp, region),
                         string_to_sign.encode(), hashlib.sha256).hexdigest()
    headers["Authorization"] = (f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
                                f"SignedHeaders={signed_headers}, Signature={signature}")

    url = f"https://{host}{canonical_path}" + (f"?{canonical_qs}" if canonical_qs else "")
    req = urllib.request.Request(url, data=body or None, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req) as response:
            return response.status, CaseInsensitiveHeaders(response.headers), \
                response.read().decode(errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, CaseInsensitiveHeaders(exc.headers), \
            exc.read().decode(errors="replace")
