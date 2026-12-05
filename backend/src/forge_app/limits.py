"""Per-user rate limits for the endpoints that cost the most (M20).

They protect the server's CPU and a workspace's own model bill (BYOK calls are paid by the
workspace). Generous for one person working, tight enough to stop a runaway script. Limits are
in-process like the login limits (see TECHNICAL_DEBT: shared limiter once there are several
instances).
"""

from forge_app.platform.ratelimit import RateLimiter

# Assistant messages (may call a connected model) and provider check/try calls.
model_calls_by_user = RateLimiter(limit=30, window_seconds=60)
# Spreadsheet previews and imports, defect evidence uploads.
uploads_by_user = RateLimiter(limit=30, window_seconds=60)
# Test-case exports and report exports (PDF and Word rendering is CPU-heavy).
exports_by_user = RateLimiter(limit=20, window_seconds=60)

ALL = (model_calls_by_user, uploads_by_user, exports_by_user)
