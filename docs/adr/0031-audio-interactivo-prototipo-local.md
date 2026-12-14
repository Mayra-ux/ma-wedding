# ADR 0031 — Audio interactivo (prototipo local), pantalla GAME OVER y luz de Navi

- **Estado:** Aceptado
- **Fecha:** 2026-11-23
- **Complementa:** ADR 0011, 0012, 0014, 0024 y 0027. Precisa una excepción a las reglas visuales de `CLAUDE.md` (rojo).

## Contexto

Mayra quiere que la invitación se sienta como un menú de Zelda: efectos de *Ocarina of Time* y *Twilight Princess* en las interacciones reales, un aviso de Navi tras un rato sin actividad y una pantalla GAME OVER al rechazar la invitación. El diseño de la invitación está aprobado y congelado.

Mayra informó (23 nov 2026) que adquirió los audios **a través de una cuenta oficial de Nintendo** y los guarda fuera del repositorio. Junto a los archivos no hay licencia, recibo ni términos de uso, así que **el alcance del permiso no se pudo verificar**. En particular, no consta que permita publicarlos en un sitio web ni redistribuirlos en un repositorio público.

## Decisión

### Los audios son solo para el prototipo local
- **Este ADR no constituye una autorización de uso, publicación ni redistribución de los materiales de Nintendo.** Registra cómo se aíslan mientras no exista un permiso verificado por escrito.
- **Dónde viven:** se copian sin modificar a `invitacion/audio-local/`, carpeta excluida en `.gitignore` (por carpeta, no por formato) y en `invitacion/.vercelignore` (carpeta y formatos de audio, por si se despliega con la CLI). Vercel publica desde git, así que nunca llegan al despliegue. Una prueba falla si algún archivo de audio (`.wav`, `.mp3`, `.ogg`, `.m4a`, `.flac`, `.aac`, `.opus`) queda versionado en cualquier carpeta.
- **Cuándo se activa:** el motor de audio solo se activa cuando la invitación corre en `localhost` o `127.0.0.1`.
- **En producción:** no se pide ningún audio, no aparecen el control de sonido ni la luz de Navi, y la invitación funciona igual. La pantalla GAME OVER sí existe, sin sonido.
- **Publicar los audios** requiere un ADR nuevo, con el permiso verificado (o archivos con licencia que lo permita), y el cambio de la condición de activación.
- **Sustituirlos:** la lógica no conoce los archivos. Un catálogo asocia cada evento (`inicio`, `seleccion`, `cursor`, `cancelar`, `panelAbrir`, `panelCerrar`, `mapa`, `regalos`, `guardadoSi`, `guardadoNo`, `gameOver`, `naviHey`, `naviListen`) con un archivo. Cambiar un sonido es cambiar una línea del catálogo.

### Archivos usados (13 de 22)
OOT_PressStart, OOT_MainMenu_Select, OOT_MainMenu_Cursor, OOT_MainMenu_Cancel, OOT_Dialogue_Done, OOT_Navi_Hey4, OOT_Navi_Listen1, TP_ItemMenu_Open, TP_ItemMenu_Close, TP_WorldMap_On, TP_Collections_Open, TP_SaveMenu_Save_Yes y «73 Game Over.mp3». No se crean interacciones para usar los demás.

### Distribución (solo interacciones que ya existen)

| Evento | Sonido |
|---|---|
| COMENZAR LA AVENTURA | OOT_PressStart |
| Capítulos del menú, «Agregar a Google Calendar», SÍ ASISTIRÉ / NO PODRÉ, − / +, ENVIAR CONFIRMACIÓN, COPIAR NÚMERO | OOT_MainMenu_Select |
| Moverse entre controles con Tab (solo teclado) | OOT_MainMenu_Cursor |
| MODIFICAR RESPUESTA, REINTENTAR (GAME OVER), monograma «volver a la portada» | OOT_MainMenu_Cancel |
| Abrir / cerrar el aviso de privacidad | TP_ItemMenu_Open / TP_ItemMenu_Close |
| CÓMO LLEGAR | TP_WorldMap_On |
| IR A LIVERPOOL | TP_Collections_Open |
| Respuesta «sí» guardada (después de la respuesta 200 de la API) | TP_SaveMenu_Save_Yes |
| Respuesta «no» guardada (después de la respuesta 200 de la API) | OOT_Dialogue_Done |
| ENVIAR CONFIRMACIÓN con NO PODRÉ → GAME OVER | 73 Game Over.mp3 |
| Cada 20 s desde COMENZAR LA AVENTURA | OOT_Navi_Hey4 → 150 ms → OOT_Navi_Listen1 |

### Motor de audio
- **Tecnología:** Web Audio API, sin dependencias. Se desbloquea con la primera interacción válida (clic, toque o tecla); antes no suena nada.
- **Carga:** bajo demanda, con caché en memoria. Si un archivo falta, silencio sin errores.
- **Un gesto, un sonido:** si un gesto dispara varios eventos, suena solo el de mayor prioridad.
- **Prioridades:**
  - los especiales (inicio, mapa, regalos, guardado, GAME OVER) no los interrumpe un sonido común;
  - un sonido común reemplaza al común anterior;
  - Navi solo suena si no hay nada sonando.
- **Silencio:** global, se recuerda en el navegador.
- **Navi** (cambio aprobado el 24 nov 2026; antes era por inactividad):
  - avisa **cada 20 s** desde que el invitado pulsa COMENZAR LA AVENTURA y el audio está habilitado;
  - clics, scroll, teclado o toques **no** reinician el temporizador, y no hay máximo de avisos;
  - en cada turno el aviso **se omite**, sin acumular, si el sonido está silenciado, la pestaña oculta, GAME OVER abierto o se está enviando el RSVP, ya suena otro efecto o sigue una secuencia de Navi;
  - un turno que llega más de 1 s tarde (pestaña dormida) también se omite;
  - un sonido de interfaz que el invitado active corta la secuencia en curso (no se superponen);
  - si el navegador suspendió el audio, se reanuda al volver a la pestaña o al llegar el turno.
- **CSP:** la invitación agrega `'self'` a `connect-src` para descargar los audios (recalculada con `api/tools/csp_invitacion.py`).

### Pantalla GAME OVER (también en producción)
- **Cuándo aparece:** al presionar ENVIAR CONFIRMACIÓN con NO PODRÉ seleccionado; así el invitado puede escribir su mensaje antes.
- **Texto:** «GAME OVER» y «Esta vez no podrás acompañarnos en la aventura».
- **Botones:**
  - **REINTENTAR** regresa al formulario intacto;
  - **CONFIRMAR QUE NO ASISTIRÉ** envía la respuesta con todo lo capturado, por el mismo flujo existente.
- **Accesibilidad:** diálogo modal, foco en el título, Esc equivale a REINTENTAR, y el foco regresa al formulario.
- **Movimiento reducido:** con esa preferencia aparece sin transición.
- **Excepción visual:** el título usa el rojo `#D7261E` **solo en esta pantalla**. El resto conserva la paleta, incluida la regla de «sin rojo».

### Elementos decorativos (solo en el prototipo local)
- **Control de sonido:** botón circular de 44 px, abajo a la derecha, marfil con borde oro viejo e ícono propio.
- **Luz de Navi:** esfera azul con brillo y vaivén sutil, dibujada con CSS. No usa sprites, modelos ni el personaje de Nintendo, y con movimiento reducido solo brilla.

## Consecuencias

- La invitación desplegada no cambia salvo por la pantalla GAME OVER y por `'self'` en `connect-src`.
- El prototipo local se prueba con `python -m http.server` o con el modo «como producción».
- Publicar audios requiere resolver primero los permisos (ver «Pendientes»).

## Pendientes

- Verificar por escrito el alcance de la licencia de los audios adquiridos (términos de la compra) antes de cualquier publicación. Hasta entonces, solo local.
