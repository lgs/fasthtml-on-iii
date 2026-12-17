from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE = (REPO_ROOT / "workers/ui/src/routes/login.py").read_text(encoding="utf-8")


def test_account_page_has_an_explicit_get_route():
    assert '@rt("/account", methods=["GET"])\nasync def account_page' in SOURCE


def test_github_callback_accepts_github_issuer_parameter():
    assert 'async def github_redirect(req: Request, sess):' in SOURCE
    assert 'req.query_params.get(key)' in SOURCE
    assert 'iss != "https://github.com/login/oauth"' in SOURCE
