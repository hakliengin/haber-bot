"""Instagram'a paylaşım (resmi "Instagram API with Instagram Login", ücretsiz) + Telegram onay modu.

Ortam değişkenleri:
  IG_USER_ID, IG_ACCESS_TOKEN            -> Instagram profesyonel hesap
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID   -> onay modu için (ücretsiz)
  GITHUB_REPOSITORY                      -> medya dosyalarının herkese açık adresi için (Actions'ta otomatik)

Instagram görsel/videoyu herkese açık bir URL'den çeker. Medyayı reponun 'media' dalına koyup
raw.githubusercontent.com adresini veriyoruz (ücretsiz)."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import requests

from .core import ROOT

IG = "https://graph.facebook.com/v21.0"   # sistem kullanıcısı anahtarı (süresiz) bu adresle çalışır


# ---------- Medyayı herkese açık hale getir ----------
def upload_media(paths: list[str]) -> list[str]:
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        raise RuntimeError("GITHUB_REPOSITORY yok: medya için herkese açık adres üretilemedi")
    wt = Path(tempfile.mkdtemp(prefix="media_"))
    git = lambda *a, cwd=wt: subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True)  # noqa: E731
    has = subprocess.run(["git", "ls-remote", "--exit-code", "--heads", "origin", "media"],
                         cwd=ROOT, capture_output=True).returncode == 0
    if has:
        git("fetch", "--depth", "1", "origin", "media", cwd=ROOT)
        git("worktree", "add", "-f", str(wt), "FETCH_HEAD", cwd=ROOT)
        git("checkout", "-B", "media")
    else:
        git("worktree", "add", "-f", "--orphan", "-b", "media", str(wt), cwd=ROOT)
    names = []
    for p in paths:
        shutil.copy(p, wt / Path(p).name)
        names.append(Path(p).name)
    git("add", *names)
    git("-c", "user.name=haber-bot", "-c", "user.email=bot@users.noreply.github.com",
        "commit", "-m", f"media {time.strftime('%Y-%m-%d %H:%M')}")
    git("push", "origin", "media")
    git("worktree", "remove", "--force", str(wt), cwd=ROOT)
    time.sleep(5)  # raw adresinin yayılması için
    return [f"https://raw.githubusercontent.com/{repo}/media/{n}" for n in names]


# ---------- Instagram ----------
def _ig(method: str, path: str, **params) -> dict:
    params["access_token"] = os.environ["IG_ACCESS_TOKEN"]
    r = requests.request(method, f"{IG}/{path}", params=params, timeout=60)
    if r.status_code >= 400:
        raise RuntimeError(f"Instagram {r.status_code}: {r.text[:300]}")
    return r.json()


def _wait(cid: str, limit: int = 300) -> None:
    for _ in range(limit // 5):
        st = _ig("GET", cid, fields="status_code").get("status_code")
        if st == "FINISHED":
            return
        if st == "ERROR":
            raise RuntimeError(f"Instagram medyayı işleyemedi: {cid}")
        time.sleep(5)
    raise TimeoutError(cid)


def post_carousel(urls: list[str], caption: str) -> str:
    uid = (os.environ.get("IG_USER_ID") or "17841459205872389")
    if len(urls) == 1:
        cid = _ig("POST", f"{uid}/media", image_url=urls[0], caption=caption)["id"]
    else:
        kids = [_ig("POST", f"{uid}/media", image_url=u, is_carousel_item="true")["id"] for u in urls]
        cid = _ig("POST", f"{uid}/media", media_type="CAROUSEL", children=",".join(kids), caption=caption)["id"]
    _wait(cid)
    return _ig("POST", f"{uid}/media_publish", creation_id=cid)["id"]


def post_reel(url: str, caption: str) -> str:
    uid = (os.environ.get("IG_USER_ID") or "17841459205872389")
    cid = _ig("POST", f"{uid}/media", media_type="REELS", video_url=url, caption=caption,
              share_to_feed="true")["id"]
    _wait(cid, 600)
    return _ig("POST", f"{uid}/media_publish", creation_id=cid)["id"]


# ---------- Telegram onay ----------
def _tg(method: str, **kw):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not tok:
        return None
    r = requests.post(f"https://api.telegram.org/bot{tok}/{method}", timeout=60, **kw)
    r.raise_for_status()
    return r.json()


def ask_approval(ref: str, caption: str, paths: list[str]) -> bool:
    """Önizlemeyi Telegram'a yollar. Cevap: /onay <ref>, /red <ref>, haber kartında /foto <ref>"""
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not chat:
        print("  (Telegram ayarlı değil, onay isteği gönderilemedi)")
        return False
    for p in paths[:2]:
        kind = "sendVideo" if p.endswith(".mp4") else "sendPhoto"
        with open(p, "rb") as fh:
            _tg(kind, data={"chat_id": chat}, files={"video" if kind == "sendVideo" else "photo": fh})
    no_photo = ref.startswith("q") or (paths and paths[0].endswith(".mp4"))   # deprem kartı ve video
    # Komutlar arasında boş satır: yanlışlıkla yanındakine dokunulmasın (kullanıcı 21.12)
    foto = "" if no_photo else (f"\n\nFotoğrafı değiştir: /foto_{ref}"
                                f"\n\nAçıklamalı video yap: /video_{ref}")
    _tg("sendMessage", data={"chat_id": chat,
                             "text": f"{caption[:3000]}\n\nOnayla: /onay_{ref}\n\nReddet: /red_{ref}{foto}"})
    return True


def notify(text: str, paths: list[str] | None = None) -> None:
    """Telegram'a bilgi amaçlı metin (ve varsa görsel) yollar; onay istemez, hata işi durdurmaz."""
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not chat:
        return
    try:
        for p in (paths or [])[:1]:
            with open(p, "rb") as fh:
                _tg("sendPhoto", data={"chat_id": chat}, files={"photo": fh})
        _tg("sendMessage", data={"chat_id": chat, "text": text[:3000]})
    except Exception as e:  # noqa: BLE001
        print(f"  ! Telegram bilgi mesajı gitmedi: {e}")


def read_decisions() -> dict[str, str]:
    """Telegram'dan gelen /onay, /red, /foto, /video komutlarını oku -> {ref: 'onay'|'red'|'foto'|'video'}"""
    res = _tg("getUpdates", data={"timeout": 0})
    out, last = {}, None
    chat = str(os.environ.get("TELEGRAM_CHAT_ID", ""))
    for u in (res or {}).get("result", []):
        last = u["update_id"]
        m = u.get("message") or {}
        if str(m.get("chat", {}).get("id")) != chat:
            continue  # yalnızca senin sohbetinden gelen komutlar geçerli
        text = (m.get("text") or "").strip().split("@")[0]      # "/onay_abc@botadi" -> "/onay_abc"
        parts = text.replace("_", " ", 1).split()               # tıklanan "/onay_abc" ya da yazılan "/onay abc"
        if len(parts) == 2 and parts[0] in ("/onay", "/red", "/foto", "/video"):
            out[parts[1]] = parts[0][1:]
        elif len(parts) >= 2 and parts[0] == "/duzelt":                  # "/duzelt_vX not metni"
            out[parts[1]] = "duzelt:" + " ".join(parts[2:])
    if last is not None:
        _tg("getUpdates", data={"offset": last + 1, "timeout": 0})
    return out
