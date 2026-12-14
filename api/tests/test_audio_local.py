"""Audio interactivo (ADR 0031), revisado sin navegador.

- Ningún archivo de audio está versionado, en ninguna carpeta (los originales son solo locales).
- `invitacion/audio-local/` está excluida de git y del despliegue de Vercel.
- El motor solo se activa en localhost / 127.0.0.1 y su catálogo usa exactamente los 13
  archivos aprobados.
- Los textos nuevos de GAME OVER son literales y el código nuevo no escribe HTML.
"""

import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HTML = (REPO / "invitacion" / "index.html").read_bytes().decode("utf-8")
AUDIO = (".wav", ".mp3", ".ogg", ".m4a", ".flac", ".aac", ".opus")
APROBADOS = {
    "inicio": "OOT_PressStart.wav",
    "seleccion": "OOT_MainMenu_Select.wav",
    "cursor": "OOT_MainMenu_Cursor.wav",
    "cancelar": "OOT_MainMenu_Cancel.wav",
    "panelAbrir": "TP_ItemMenu_Open.wav",
    "panelCerrar": "TP_ItemMenu_Close.wav",
    "mapa": "TP_WorldMap_On.wav",
    "regalos": "TP_Collections_Open.wav",
    "guardadoSi": "TP_SaveMenu_Save_Yes.wav",
    "guardadoNo": "OOT_Dialogue_Done.wav",
    "gameOver": "73 Game Over.mp3",
    "naviHey": "OOT_Navi_Hey4.wav",
    "naviListen": "OOT_Navi_Listen1.wav",
}


def _modulo_audio() -> str:
    inicio = HTML.index("// Audio (ADR 0031)")
    return HTML[inicio : HTML.index("// Anillo de la portada")]


def test_ningun_audio_versionado() -> None:
    versionados = subprocess.run(  # noqa: S603
        ["git", "ls-files"],  # noqa: S607
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    assert [f for f in versionados if f.lower().endswith(AUDIO)] == []


def test_la_carpeta_local_esta_excluida_de_git_y_de_vercel() -> None:
    r = subprocess.run(  # noqa: S603
        ["git", "check-ignore", "-q", "invitacion/audio-local/OOT_PressStart.wav"],  # noqa: S607
        cwd=REPO,
        check=False,
    )
    assert r.returncode == 0
    assert "invitacion/audio-local/" in (REPO / ".gitignore").read_text(encoding="utf-8")
    vercel = (REPO / "invitacion" / ".vercelignore").read_text(encoding="utf-8").splitlines()
    assert "audio-local/" in vercel and "*.mp3" in vercel and "*.wav" in vercel


def test_el_build_del_panel_no_lleva_audios() -> None:
    dist = REPO / "panel" / "dist"
    if dist.exists():
        assert [p for p in dist.rglob("*") if p.suffix.lower() in AUDIO] == []


def test_el_motor_solo_se_activa_en_localhost() -> None:
    modulo = _modulo_audio()
    assert r"if (!/^(localhost|127\.0\.0\.1)$/.test(location.hostname)" in modulo
    assert "var CARPETA = 'audio-local/';" in modulo


def test_catalogo_con_los_13_archivos_aprobados() -> None:
    catalogo = dict(re.findall(r"(\w+):\s*\{archivo: '([^']+)'", _modulo_audio()))
    assert catalogo == APROBADOS


def test_navi_cada_20_s_con_pausa_de_150_ms() -> None:
    modulo = _modulo_audio()
    assert "var NAVI_CADA = 20000, NAVI_PAUSA = 150, NAVI_TOLERANCIA = 1000;" in modulo
    assert "NAVI_MAX" not in modulo  # sin máximo de avisos
    assert "if (MAPA[i][1] === 'inicio') iniciarNavi();" in modulo  # arranca con COMENZAR


def test_navi_no_depende_de_la_actividad() -> None:
    modulo = _modulo_audio()
    assert "function interaccion(" not in modulo and ", interaccion," not in modulo
    assert not re.search(r"\[\s*'pointerdown', 'keydown', 'touchstart', 'wheel', 'scroll'", modulo)


def test_audios_desde_rutas_relativas_del_proyecto() -> None:
    script = HTML[HTML.index("<script>") :]
    for prohibido in ("C:\\", "C:/", "file://", "Downloads", "sonidos zelda", "localhost:8081"):
        assert prohibido not in script, prohibido
    assert "fetch(CARPETA + encodeURIComponent(CATALOGO[id].archivo)" in _modulo_audio()


def test_no_depende_de_vercel() -> None:
    assert "vercel" not in HTML.lower()


@pytest.mark.parametrize(
    "texto",
    [
        '<h2 id="go-t" tabindex="-1">GAME OVER</h2>',
        "Esta vez no podrás acompañarnos en la aventura",
        ">REINTENTAR</button>",
        ">CONFIRMAR QUE NO ASISTIRÉ</button>",
        'role="dialog" aria-modal="true"',
    ],
)
def test_textos_de_game_over(texto: str) -> None:
    assert texto in HTML


def test_el_rojo_solo_en_game_over() -> None:
    estilos = HTML[HTML.index("<style>") : HTML.index("</style>", HTML.index("<style>") + 10)]
    usos = [ln for ln in HTML.splitlines() if "#D7261E" in ln]
    assert len(usos) == 1 and usos[0].startswith(".go h2{")
    assert "#D7261E" not in estilos.replace(usos[0], "")


def test_el_codigo_nuevo_no_escribe_html() -> None:
    modulo = _modulo_audio()
    for prohibido in ("innerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert prohibido not in modulo


def test_el_envio_negativo_pasa_por_game_over() -> None:
    assert "if (attNo.checked) { abrirGameOver(); return; }" in HTML
    assert "sonido.tocar(res.json.respuesta.asiste ? 'guardadoSi' : 'guardadoNo');" in HTML
