"""Audio interactivo y GAME OVER en Chrome real (ADR 0031). Solo con E2E=1.

La invitación se sirve desde una copia temporal con audios de PRUEBA generados aquí (silencio
breve en WAV); los originales nunca se usan ni se copian. La API se simula en el navegador.
Cada sonido que realmente empieza a sonar emite el evento `ma:sonido`, que la prueba registra.
"""

import io
import json
import os
import shutil
import threading
import time
import wave
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("E2E"), reason="solo con E2E=1 (check --e2e)")
sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

REPO = Path(__file__).resolve().parents[2]
INVITACION = REPO / "invitacion"
TOKEN = "tokenficticio" + "0" * 9  # 22 caracteres, ficticio y de baja entropía (gitleaks)
API = "http://localhost:8000/api/v1/public/invitation/"
ARCHIVOS = {
    "OOT_PressStart.wav": 0.2,
    "OOT_MainMenu_Select.wav": 0.1,
    "OOT_MainMenu_Cursor.wav": 0.1,
    "OOT_MainMenu_Cancel.wav": 0.1,
    "TP_ItemMenu_Open.wav": 0.1,
    "TP_ItemMenu_Close.wav": 0.1,
    "TP_WorldMap_On.wav": 0.1,
    "TP_Collections_Open.wav": 0.1,
    "TP_SaveMenu_Save_Yes.wav": 0.3,
    "OOT_Dialogue_Done.wav": 0.2,
    "73 Game Over.mp3": 25.0,  # WAV con ese nombre: el navegador detecta el formato real
    "OOT_Navi_Hey4.wav": 0.3,
    "OOT_Navi_Listen1.wav": 0.3,
}
REGISTRO = """
window.__sonidos = [];
document.addEventListener('ma:sonido', e => window.__sonidos.push(e.detail.id));
document.addEventListener('securitypolicyviolation', e =>
  window.__csp(e.violatedDirective + ' ' + (e.blockedURI || '')));
"""


def _wav(segundos: float) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * int(8000 * segundos))
    return buf.getvalue()


def _servir(carpeta: Path):  # noqa: ANN202
    manejador = partial(SimpleHTTPRequestHandler, directory=str(carpeta))
    manejador.log_message = lambda *a: None
    srv = ThreadingHTTPServer(("127.0.0.1", 0), manejador)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


@pytest.fixture(scope="module")
def sitio(tmp_path_factory):  # noqa: ANN001, ANN201
    """Copia de invitacion/ (sin audio-local real) con audios de prueba."""
    carpeta = tmp_path_factory.mktemp("invitacion")
    shutil.copytree(
        INVITACION, carpeta, dirs_exist_ok=True, ignore=shutil.ignore_patterns("audio-local")
    )
    (carpeta / "audio-local").mkdir()
    for nombre, seg in ARCHIVOS.items():
        (carpeta / "audio-local" / nombre).write_bytes(_wav(seg))
    srv = _servir(carpeta)
    yield {"carpeta": carpeta, "puerto": srv.server_port}
    srv.shutdown()


@pytest.fixture(scope="module")
def navegador():  # noqa: ANN201
    with sync_api.sync_playwright() as p:
        b = None
        for canal in ("chrome", "msedge"):
            try:
                b = p.chromium.launch(
                    channel=canal,
                    headless=True,
                    args=["--host-resolver-rules=MAP invitacion.prueba 127.0.0.1"],
                )
                break
            except Exception:  # noqa: BLE001, S112
                continue
        if b is None:
            pytest.fail("No se encontró Chrome ni Edge instalados")
        yield b
        b.close()


class Pagina:
    """Una visita: API simulada, registro de sonidos, CSP, errores y peticiones de audio."""

    def __init__(
        self, navegador, sitio, host="127.0.0.1", movil=False, estado_respuesta=(200,), ancho=390
    ):  # noqa: ANN001
        self.envios: list[dict] = []
        self.estados = list(estado_respuesta)
        self.csp: list[str] = []
        self.errores: list[str] = []
        self.audios: list[str] = []
        opciones = {"locale": "es-MX", "viewport": {"width": ancho, "height": 900}}
        if movil:
            opciones |= {"is_mobile": True, "has_touch": True}
        self.ctx = navegador.new_context(**opciones)
        self.ctx.expose_function("__csp", lambda v: self.csp.append(v))
        self.ctx.add_init_script(REGISTRO)
        self.ctx.route(API + "**", self._api)
        self.ctx.route("https://www.google.com/**", lambda r: r.abort())
        self.ctx.route("https://calendar.google.com/**", lambda r: r.abort())
        self.ctx.route("https://mesaderegalos.liverpool.com.mx/**", lambda r: r.abort())
        self.page = self.ctx.new_page()
        self.page.on("popup", lambda emergente: emergente.close())  # CÓMO LLEGAR / LIVERPOOL
        self.page.on("pageerror", lambda e: self.errores.append(str(e)))
        self.page.on("request", lambda r: "/audio-local/" in r.url and self.audios.append(r.url))
        self.page.clock.install()
        self.base = f"http://{host}:{sitio['puerto']}"

    def _api(self, route) -> None:  # noqa: ANN001
        cors = {
            "access-control-allow-origin": "*",
            "access-control-allow-headers": "content-type",
            "access-control-allow-methods": "POST",
        }
        r = route.request
        if r.method == "OPTIONS":
            route.fulfill(status=204, headers=cors)
            return
        cuerpo = json.loads(r.post_data or "{}")
        if r.url.endswith("/lookup"):
            datos = {
                "nombre_mostrar": "Familia Ficticia",
                "pases": 3,
                "fecha_limite": "2027-01-31T00:00:00-06:00",
                "fecha_limite_mostrar": "2027-01-30",
                "estado": "abierta",
                "abierta_hasta": None,
                "respuesta": None,
            }
            route.fulfill(
                status=200, headers=cors, content_type="application/json", body=json.dumps(datos)
            )
            return
        self.envios.append(cuerpo)
        estado = self.estados.pop(0) if len(self.estados) > 1 else self.estados[0]
        time.sleep(0.3)  # la respuesta tarda: el sonido de éxito debe esperar al 200
        if estado != 200:
            route.fulfill(status=estado, headers=cors, content_type="application/json", body="{}")
            return
        resp = {
            "respuesta": {
                "asiste": cuerpo["asiste"],
                "confirmados": cuerpo["confirmados"],
                "alergias": cuerpo["alergias"],
                "mensaje": cuerpo["mensaje"],
                "actualizada": "2026-11-23T12:00:00-06:00",
            }
        }
        route.fulfill(
            status=200, headers=cors, content_type="application/json", body=json.dumps(resp)
        )

    def abrir(self, con_token: bool = True) -> None:
        self.page.goto(
            self.base + "/" + (f"#t={TOKEN}" if con_token else ""), wait_until="networkidle"
        )
        if con_token:
            expect(self.page.locator("#rsvp-nombre")).to_have_text("Familia Ficticia")

    def sonidos(self) -> list[str]:
        return self.page.evaluate("window.__sonidos.slice()")

    def esperar_sonidos(self, n: int) -> list[str]:
        self.page.wait_for_function("n => window.__sonidos.length >= n", arg=n, timeout=5000)
        return self.sonidos()

    def calma(self, ms: int = 400) -> None:
        """Deja pasar tiempo real (audio y tareas) sin interacción."""
        self.page.wait_for_timeout(ms)

    def limpiar(self) -> None:
        self.page.evaluate("window.__sonidos.length = 0")

    def revisar(self) -> None:
        assert self.csp == [], self.csp
        assert self.errores == [], self.errores

    def cerrar(self) -> None:
        self.ctx.close()


@pytest.fixture
def visita(navegador, sitio):  # noqa: ANN001, ANN201
    abiertas: list[Pagina] = []

    def nueva(**kw) -> Pagina:  # noqa: ANN003
        p = Pagina(navegador, sitio, **kw)
        abiertas.append(p)
        return p

    yield nueva
    for p in abiertas:
        p.cerrar()


def _ir_a_confirmar(p: Pagina) -> None:
    p.page.locator("#confirmar").scroll_into_view_if_needed()


# =========================================================================== 1–3: inicio y botones
def test_nada_suena_ni_se_descarga_antes_de_interactuar(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    p.page.clock.fast_forward(30_000)  # ni Navi sin una primera interacción
    p.calma(600)
    assert p.sonidos() == [] and p.audios == []
    assert p.page.locator("#snd").is_visible()  # control discreto visible en local
    p.revisar()


def test_comenzar_la_aventura_suena_una_vez(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    p.page.locator('a.btn[href="#aventura"]').click()
    assert p.esperar_sonidos(1) == ["inicio"]
    p.calma()
    assert p.sonidos() == ["inicio"]
    p.revisar()


def test_botones_sin_duplicados(visita) -> None:  # noqa: ANN001
    p = visita(ancho=1440)  # el menú de capítulos completo solo se ve en pantallas anchas
    p.abrir()
    p.page.locator(".nav ul a[href='#fecha']").click()
    p.esperar_sonidos(1)
    p.calma()
    _ir_a_confirmar(p)
    p.limpiar()
    p.page.locator("label[for='att-no']").click()  # label + radio = un gesto, un sonido
    p.calma()
    assert p.sonidos() == ["seleccion"]
    p.limpiar()
    p.page.locator("#rsvp-ver-aviso").click()  # abre el aviso de privacidad (panel existente)
    p.calma()
    assert p.sonidos() == ["panelAbrir"]
    p.limpiar()
    p.page.locator("#aviso-privacidad summary").click()
    p.calma()
    assert p.sonidos() == ["panelCerrar"]
    p.limpiar()
    p.page.locator("#gift-copy").click()
    p.calma()
    assert p.sonidos() == ["seleccion"]
    p.limpiar()
    p.page.keyboard.press("Tab")
    p.calma()
    assert p.sonidos() == ["cursor"]
    p.revisar()


def test_mapa_y_regalos(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    p.page.locator('a[href*="google.com/maps"]').first.click()
    assert p.esperar_sonidos(1) == ["mapa"]
    p.calma()
    p.limpiar()
    p.page.locator('a[href*="mesaderegalos"]').click()
    assert p.esperar_sonidos(1) == ["regalos"]
    p.revisar()


# =========================================================================== Navi: cada 20 s
# El reloj de la página es simulado: run_for avanza disparando cada temporizador a su hora.
def _comenzar(p: Pagina) -> None:
    p.page.locator('a.btn[href="#aventura"]').click()
    assert p.esperar_sonidos(1) == ["inicio"]
    p.calma(300)
    p.limpiar()


def _ocultar(p: Pagina, oculta: bool) -> None:
    p.page.evaluate(
        "o => { Object.defineProperty(document, 'hidden', {value: o, configurable: true});"
        " document.dispatchEvent(new Event('visibilitychange')); }",
        oculta,
    )


def test_navi_no_suena_antes_de_comenzar_la_aventura(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    p.page.locator("#gift-copy").click()  # otra interacción: el audio se habilita, Navi no
    p.esperar_sonidos(1)
    p.page.mouse.move(200, 400)
    p.page.mouse.wheel(0, 300)
    p.page.clock.run_for(65_000)
    p.calma(400)
    assert "naviHey" not in p.sonidos()
    p.revisar()


def test_navi_cada_20_segundos_hey_luego_listen_sin_superposicion(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    _comenzar(p)
    p.page.clock.run_for(18_500)
    p.calma(200)
    assert p.sonidos() == [] and p.page.locator("#navi").is_hidden()
    p.page.clock.run_for(1_500)  # 20 s
    assert p.esperar_sonidos(1) == ["naviHey"]
    expect(p.page.locator("#navi")).to_be_visible()
    assert p.esperar_sonidos(2) == ["naviHey", "naviListen"]  # Hey → 150 ms → Listen
    expect(p.page.locator("#navi")).to_be_hidden(timeout=3000)
    p.page.clock.run_for(20_000)  # 40 s: segundo aviso
    assert p.esperar_sonidos(4) == ["naviHey", "naviListen"] * 2
    for turno in (3, 4, 5):  # sin máximo: 60, 80 y 100 s (de turno en turno: el audio es real)
        p.calma(300)
        p.page.clock.run_for(20_000)
        p.esperar_sonidos(2 * turno)
    p.calma(600)
    assert p.sonidos() == ["naviHey", "naviListen"] * 5  # alternan: nunca se superponen
    p.revisar()


def test_clics_scroll_y_teclado_no_reinician_el_temporizador(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    _comenzar(p)
    p.page.clock.run_for(10_000)
    p.page.mouse.move(200, 400)
    p.page.mouse.wheel(0, 200)
    p.page.mouse.click(5, 400)
    p.page.keyboard.press("Shift")
    p.calma(300)
    p.page.clock.run_for(9_800)  # ≈ 20 s desde COMENZAR: suena aunque hubo actividad
    assert p.esperar_sonidos(1) == ["naviHey"]
    p.revisar()


def test_un_turno_tardio_se_omite_sin_acumular(visita) -> None:  # noqa: ANN001
    """Pestaña dormida: el temporizador llega tarde; ese turno se omite y no hay ráfaga."""
    p = visita()
    p.abrir()
    _comenzar(p)
    p.page.clock.fast_forward(65_000)  # salto: un único turno, tardío → se omite
    p.calma(500)
    assert p.sonidos() == []
    p.page.clock.run_for(15_000)  # siguiente turno a los 80 s
    assert p.esperar_sonidos(2) == ["naviHey", "naviListen"]
    p.calma(600)
    assert p.sonidos() == ["naviHey", "naviListen"]
    p.revisar()


def test_pestana_oculta_no_reproduce_avisos(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    _comenzar(p)
    _ocultar(p, True)
    p.page.clock.run_for(45_000)
    p.calma(400)
    assert p.sonidos() == []
    _ocultar(p, False)
    p.page.clock.run_for(20_000)  # vuelve en el siguiente turno
    assert p.esperar_sonidos(1)[0] == "naviHey"
    p.revisar()


def test_game_over_tiene_prioridad_sobre_navi(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    _comenzar(p)
    _ir_a_confirmar(p)
    p.page.locator("label[for='att-no']").click()
    p.page.locator("#rsvp-enviar").click()
    expect(p.page.locator("#game-over")).to_be_visible()
    p.esperar_sonidos(2)  # seleccion + gameOver
    p.page.clock.run_for(22_000)  # pasa el turno de los 20 s con GAME OVER sonando
    p.calma(400)
    assert "naviHey" not in p.sonidos()
    p.page.locator("#go-reintentar").click()
    p.calma(300)
    p.page.clock.run_for(18_500)  # siguiente turno (40 s): ya sin GAME OVER
    p.page.wait_for_function("() => window.__sonidos.includes('naviHey')", timeout=5000)
    p.revisar()


def test_silencio_impide_toda_reproduccion(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    p.page.locator("#snd").click()
    expect(p.page.locator("#snd")).to_have_attribute("aria-pressed", "true")
    expect(p.page.locator("#snd")).to_have_attribute("aria-label", "Activar sonido")
    p.page.locator('a.btn[href="#aventura"]').click()  # Navi arranca, pero en silencio
    p.page.locator("#gift-copy").click()
    p.page.clock.run_for(65_000)
    p.calma(600)
    assert p.sonidos() == []
    p.page.locator("#snd").click()  # se reactiva
    p.page.locator("#gift-copy").click()
    assert p.esperar_sonidos(1) == ["seleccion"]
    p.page.clock.run_for(20_000)  # y Navi vuelve en su siguiente turno
    p.page.wait_for_function("() => window.__sonidos.includes('naviHey')", timeout=5000)
    p.revisar()


# =========================================================================== 9–12: RSVP
def test_si_guardado_suena_despues_del_200(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    _ir_a_confirmar(p)
    p.page.locator("#rsvp-enviar").click()
    p.page.wait_for_function("() => window.__sonidos.includes('guardadoSi')", timeout=5000)
    expect(p.page.locator("#rsvp-done")).to_be_visible()
    assert p.envios == [
        {"token": TOKEN, "asiste": True, "confirmados": 3, "alergias": None, "mensaje": None}
    ]
    assert p.sonidos() == ["seleccion", "guardadoSi"]
    p.revisar()


def test_game_over_reintentar_y_confirmar(visita) -> None:  # noqa: ANN001
    p = visita()
    p.abrir()
    _ir_a_confirmar(p)
    page = p.page
    page.locator("label[for='att-no']").click()
    page.locator("#rsvp-msg").fill("¡Felicidades! Mensaje ficticio.")
    p.calma()
    p.limpiar()
    page.locator("#rsvp-enviar").click()
    expect(page.locator("#game-over")).to_be_visible()
    expect(page.locator("#go-t")).to_be_focused()
    assert p.esperar_sonidos(1) == ["gameOver"]  # un gesto, un sonido: GAME OVER gana a «seleccion»
    assert p.envios == []  # nada se registra todavía
    # REINTENTAR: formulario intacto
    page.locator("#go-reintentar").click()
    expect(page.locator("#game-over")).to_be_hidden()
    expect(page.locator("#rsvp-enviar")).to_be_focused()
    assert page.locator("#att-no").is_checked()
    assert page.locator("#rsvp-msg").input_value() == "¡Felicidades! Mensaje ficticio."
    assert p.envios == []
    # Esc también sale
    page.locator("#rsvp-enviar").click()
    expect(page.locator("#game-over")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#game-over")).to_be_hidden()
    # el foco queda atrapado en el diálogo
    page.locator("#rsvp-enviar").click()
    page.keyboard.press("Tab")
    expect(page.locator("#go-reintentar")).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.locator("#go-confirmar")).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.locator("#go-reintentar")).to_be_focused()
    # CONFIRMAR: se guarda asiste=false con el mensaje, y Dialogue_Done tras el 200.
    # Antes de limpiar el registro, espera a que suene el GAME OVER de esta apertura (la 2.ª, con
    # Esc, se canceló antes de sonar): así se comprueba que confirmar lo detiene.
    page.wait_for_function("() => window.__sonidos.filter(x => x === 'gameOver').length >= 2")
    p.limpiar()
    page.locator("#go-confirmar").click()
    page.wait_for_function("() => window.__sonidos.includes('guardadoNo')", timeout=5000)
    expect(page.locator("#done-title")).to_have_text("Gracias por avisarnos")
    assert p.envios == [
        {
            "token": TOKEN,
            "asiste": False,
            "confirmados": 0,
            "alergias": None,
            "mensaje": "¡Felicidades! Mensaje ficticio.",
        }
    ]
    assert "gameOver" not in p.sonidos()  # GAME OVER se detuvo al confirmar: no se superpone
    p.revisar()


def test_error_al_confirmar_conserva_el_formulario_y_permite_reintentar(visita) -> None:  # noqa: ANN001
    p = visita(estado_respuesta=(500, 200))
    p.abrir()
    _ir_a_confirmar(p)
    page = p.page
    page.locator("label[for='att-no']").click()
    page.locator("#rsvp-msg").fill("Mensaje ficticio")
    page.locator("#rsvp-enviar").click()
    page.locator("#go-confirmar").dblclick()  # doble clic: un solo envío
    expect(page.locator("#rsvp-error")).to_be_visible()
    expect(page.locator("#rsvp-form")).to_be_visible()
    assert len(p.envios) == 1
    assert page.locator("#rsvp-msg").input_value() == "Mensaje ficticio"
    p.calma()
    assert "guardadoNo" not in p.sonidos()
    page.locator("#rsvp-enviar").click()
    page.locator("#go-confirmar").click()
    page.wait_for_function("() => window.__sonidos.includes('guardadoNo')", timeout=5000)
    assert len(p.envios) == 2 and p.envios[1]["mensaje"] == "Mensaje ficticio"
    p.revisar()


# =========================================================================== robustez y producción
def test_un_archivo_faltante_no_rompe_la_pagina(navegador, sitio, visita) -> None:  # noqa: ANN001
    faltante = sitio["carpeta"] / "audio-local" / "TP_WorldMap_On.wav"
    guardado = faltante.read_bytes()
    faltante.unlink()
    try:
        p = visita()
        p.abrir()
        p.page.locator('a[href*="google.com/maps"]').first.click()
        p.calma(800)
        assert "mapa" not in p.sonidos()
        p.page.locator("#gift-copy").click()
        assert p.esperar_sonidos(1) == ["seleccion"]  # el resto sigue sonando
        assert p.errores == [] and p.csp == []
    finally:
        faltante.write_bytes(guardado)


def test_en_produccion_no_hay_audio_ni_controles_y_game_over_funciona(visita) -> None:  # noqa: ANN001
    p = visita(host="invitacion.prueba")
    p.abrir()
    page = p.page
    page.locator('a.btn[href="#aventura"]').click()
    page.locator("#gift-copy").click()
    page.clock.fast_forward(60_000)
    p.calma(600)
    assert p.audios == [] and p.sonidos() == []
    assert page.locator("#snd").is_hidden() and page.locator("#navi").is_hidden()
    _ir_a_confirmar(p)
    page.locator("label[for='att-no']").click()
    page.locator("#rsvp-enviar").click()
    expect(page.locator("#game-over")).to_be_visible()
    page.locator("#go-confirmar").click()
    expect(page.locator("#done-title")).to_have_text("Gracias por avisarnos")
    assert len(p.envios) == 1 and p.envios[0]["asiste"] is False
    p.revisar()


def test_movil_tactil(visita) -> None:  # noqa: ANN001
    p = visita(movil=True)
    p.abrir()
    page = p.page
    page.locator('a.btn[href="#aventura"]').tap()
    assert p.esperar_sonidos(1) == ["inicio"]
    _ir_a_confirmar(p)
    page.locator("label[for='att-no']").tap()
    page.locator("#rsvp-enviar").tap()
    expect(page.locator("#game-over")).to_be_visible()
    ancho = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    assert ancho[0] <= ancho[1]  # sin scroll horizontal
    caja = page.locator("#go-confirmar").bounding_box()
    assert caja["height"] >= 44 and caja["x"] >= 0 and caja["x"] + caja["width"] <= 390
    caja_snd = page.locator("#snd").bounding_box()
    assert caja_snd["width"] >= 44 and caja_snd["height"] >= 44
    page.locator("#go-confirmar").tap()
    page.wait_for_function("() => window.__sonidos.includes('guardadoNo')", timeout=5000)
    p.revisar()
