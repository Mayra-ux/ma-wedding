"""RSVP con la API REAL después de GAME OVER (ADR 0031). Solo con E2E=1.

La invitación (copia con audios de prueba) se abre en Chrome; sus llamadas a la API se envían a un
uvicorn real con la DB de pruebas. Se verifica en la base lo que quedó guardado: «sí» con sus
lugares, y «no» confirmado en GAME OVER con el mensaje capturado. Datos ficticios.
"""

import os
import threading
import time

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.skipif(not os.environ.get("E2E"), reason="solo con E2E=1 (check --e2e)")
sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

import uvicorn  # noqa: E402

from app.config import Settings  # noqa: E402
from app.db import make_sessionmaker  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.db.util import invitacion_con_enlace, llaves_de_prueba, versiones  # noqa: E402
from tests.test_audio_e2e import navegador, sitio  # noqa: E402, F401  (fixtures)


@pytest.fixture
def api_real(app_engine, reloj, limpiar, sitio):  # noqa: ANN001, ANN201, F811
    llaves = llaves_de_prueba()
    origen = f"http://127.0.0.1:{sitio['puerto']}"
    app = create_app(
        Settings(invitation_origin=origen),
        sesiones=make_sessionmaker(app_engine),
        llaves=llaves,
        reloj=reloj,
    )
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    hilo = threading.Thread(target=server.run, daemon=True)
    hilo.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    puerto = server.servers[0].sockets[0].getsockname()[1]
    yield {"llaves": llaves, "base": f"http://127.0.0.1:{puerto}", "origen": origen}
    server.should_exit = True
    hilo.join(10)


def _abrir(navegador, api_real, token):  # noqa: ANN001, ANN202, F811
    ctx = navegador.new_context(viewport={"width": 390, "height": 844}, locale="es-MX")
    csp: list[str] = []
    ctx.expose_function("__csp", lambda v: csp.append(v))
    ctx.add_init_script(
        "window.__s=[];document.addEventListener('ma:sonido',e=>window.__s.push(e.detail.id));"
        "document.addEventListener('securitypolicyviolation',e=>window.__csp(e.violatedDirective))"
    )
    # api-base es http://localhost:8000: se reenvía al uvicorn de la prueba (misma petición).
    ctx.route(
        "http://localhost:8000/**",
        lambda r: r.continue_(url=r.request.url.replace("http://localhost:8000", api_real["base"])),
    )
    page = ctx.new_page()
    errores: list[str] = []
    page.on("pageerror", lambda e: errores.append(str(e)))
    page.goto(f"{api_real['origen']}/#t={token}", wait_until="networkidle")
    expect(page.locator("#rsvp-nombre")).to_have_text("Familia Ficticia Real")
    page.locator("#confirmar").scroll_into_view_if_needed()
    return ctx, page, csp, errores


def test_si_y_no_con_game_over_se_guardan_en_la_api(navegador, api_real, app_engine) -> None:  # noqa: ANN001, F811
    inv = invitacion_con_enlace(
        app_engine, api_real["llaves"], nombre_mostrar="Familia Ficticia Real", adultos=3
    )
    ctx, page, csp, errores = _abrir(navegador, api_real, inv["token"])
    # «Sí» con 2 lugares
    page.locator("#dec").click()
    page.locator("#rsvp-enviar").click()
    expect(page.locator("#rsvp-done")).to_be_visible()
    page.wait_for_function("() => window.__s.includes('guardadoSi')", timeout=5000)
    assert versiones(app_engine, inv["id"])[-1][:4] == (1, True, True, 2)
    # Modificar → «NO PODRÉ» con mensaje → GAME OVER → REINTENTAR → CONFIRMAR
    page.locator("#rsvp-edit").click()
    page.locator("label[for='att-no']").click()
    page.locator("#rsvp-msg").fill("Un abrazo, mensaje ficticio")
    page.locator("#rsvp-enviar").click()
    expect(page.locator("#game-over")).to_be_visible()
    assert len(versiones(app_engine, inv["id"])) == 1  # nada nuevo hasta confirmar
    page.locator("#go-reintentar").click()
    expect(page.locator("#game-over")).to_be_hidden()
    assert len(versiones(app_engine, inv["id"])) == 1
    page.locator("#rsvp-enviar").click()
    page.locator("#go-confirmar").click()
    expect(page.locator("#done-title")).to_have_text("Gracias por avisarnos")
    page.wait_for_function("() => window.__s.includes('guardadoNo')", timeout=5000)
    filas = versiones(app_engine, inv["id"])
    assert len(filas) == 2
    assert filas[-1] == (2, True, False, 0, None, "Un abrazo, mensaje ficticio", "invitado")
    assert filas[0][1] is False  # la anterior deja de estar vigente (historial)
    with app_engine.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM version_respuesta WHERE vigente")) == 1
    assert csp == [] and errores == []
    ctx.close()
