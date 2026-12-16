"""Pruebas del backend sin red: se simula la respuesta de api.fxtwitter.com.

Ejecutar con: python -m unittest -v
Solo usa la stdlib (unittest + mock), sin dependencias nuevas.
"""

import io
import json
import unittest
from unittest.mock import patch

from fastapi import HTTPException

import app as app_module
from app import TweetRequest, _fxtwitter_extract, _parse_media, get_media


def _respuesta_fxtwitter(payload):
    """Sustituto de urlopen que devuelve el payload como JSON."""
    return io.BytesIO(json.dumps(payload).encode("utf-8"))


PAYLOAD_OK = {
    "code": 200,
    "tweet": {
        "text": "Hola mundo",
        "author": {"name": "Ana", "screen_name": "ana", "url": "https://x.com/ana"},
        "created_at": "Wed Jul 30 12:00:00 +0000 2026",
        "likes": 10,
        "retweets": 2,
        "replies": 1,
        "views": 100,
        "media": {
            "all": [
                {"type": "photo", "url": "https://img/foto.jpg", "width": 800, "height": 600},
                {"type": "video", "url": "https://video/clip.mp4", "thumbnail_url": "https://img/mini.jpg"},
                {"type": "video", "url": "https://video/stream.m3u8"},
                {"type": "desconocido", "url": "https://img/ignorado"},
            ]
        },
        "quote": {
            "text": "Citado",
            "author": {"name": "Luis", "screen_name": "luis"},
            "created_at": "fecha-rara",
            "likes": 5,
            "media": {"all": [{"type": "gif", "url": "https://video/anim.mp4"}]},
            "url": "https://x.com/luis/status/1",
        },
    },
}


class TestParseMedia(unittest.TestCase):
    def test_foto(self):
        media = _parse_media({"type": "photo", "url": "u", "width": 1, "height": 2})
        self.assertEqual(media["type"], "image")
        self.assertEqual(media["thumbnail"], "u")

    def test_video_mp4_y_hls(self):
        self.assertEqual(_parse_media({"type": "video", "url": "a.mp4"})["format"], "mp4")
        self.assertEqual(_parse_media({"type": "video", "url": "a.m3u8"})["format"], "hls")

    def test_tipo_desconocido_se_descarta(self):
        self.assertIsNone(_parse_media({"type": "audio", "url": "a.mp3"}))
        self.assertIsNone(_parse_media({}))


class TestFxtwitterExtract(unittest.TestCase):
    def test_extrae_tweet_media_y_quote(self):
        with patch.object(
            app_module.urllib.request, "urlopen",
            return_value=_respuesta_fxtwitter(PAYLOAD_OK),
        ) as urlopen:
            result = _fxtwitter_extract("123")

        # Se pide el tweet por id a la API de fxtwitter.
        self.assertIn("/status/123", urlopen.call_args[0][0].full_url)
        self.assertEqual(result["text"], "Hola mundo")
        self.assertEqual(result["author"]["handle"], "ana")
        self.assertEqual(result["date"], "2026-07-30T12:00:00+00:00")
        self.assertEqual(result["stats"]["likes"], 10)
        # La foto, el mp4 y el HLS entran; el tipo desconocido se descarta.
        self.assertEqual([m["type"] for m in result["media"]], ["image", "video", "video"])
        self.assertEqual(result["media"][2]["format"], "hls")
        # El quote conserva su media y una fecha no parseable pasa tal cual.
        self.assertEqual(result["quote"]["text"], "Citado")
        self.assertEqual(result["quote"]["date"], "fecha-rara")
        self.assertEqual(len(result["quote"]["media"]), 1)

    def test_codigo_no_200_devuelve_none(self):
        with patch.object(
            app_module.urllib.request, "urlopen",
            return_value=_respuesta_fxtwitter({"code": 404}),
        ):
            self.assertIsNone(_fxtwitter_extract("123"))


class TestGetMedia(unittest.TestCase):
    def test_url_invalida_400(self):
        for url in ("https://ejemplo.com/status/1", "no es una url", ""):
            with self.subTest(url=url), self.assertRaises(HTTPException) as ctx:
                get_media(TweetRequest(url=url))
            self.assertEqual(ctx.exception.status_code, 400)

    def test_url_valida_devuelve_tweet(self):
        with patch.object(
            app_module.urllib.request, "urlopen",
            return_value=_respuesta_fxtwitter(PAYLOAD_OK),
        ):
            data = get_media(TweetRequest(url="https://x.com/ana/status/123?s=20"))
        self.assertEqual(data["tweet"]["text"], "Hola mundo")
        self.assertEqual(len(data["media"]), 3)
        self.assertIsNotNone(data["quote"])

    def test_tweet_no_encontrado_404(self):
        with patch.object(app_module, "_fxtwitter_extract", return_value=None):
            with self.assertRaises(HTTPException) as ctx:
                get_media(TweetRequest(url="https://twitter.com/ana/status/123"))
        self.assertEqual(ctx.exception.status_code, 404)

    def test_fallo_de_red_422(self):
        with patch.object(
            app_module.urllib.request, "urlopen", side_effect=OSError("sin red")
        ):
            with self.assertRaises(HTTPException) as ctx:
                get_media(TweetRequest(url="https://x.com/ana/status/123"))
        self.assertEqual(ctx.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
