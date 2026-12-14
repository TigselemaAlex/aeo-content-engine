# Como se hace la pagina interactiva

Leela solo si el cambio trae una formula o un concepto nuevo. Si no, no hay pagina: cuesta tokens.

**Parte de la pagina anterior.** El encargo trae la ruta local de la ultima pagina publicada (por ejemplo, la de la T2.7 y la de la camara virtual): conserva su estructura, estilos, colores y controles, y cambia solo el concepto y los datos. No diseñes desde cero. Escribe un unico `.html` en la ruta que te den.

## Contenido

- Muestra el concepto **sobre datos reales** que obtengas ejecutando el codigo (por ejemplo, la posicion de la ventana fotograma a fotograma), con controles para mover un valor y ver el efecto.
- Textos de la pagina en español; `<title>` de 2 a 4 palabras.

## Forma

- Colores como variables en `:root`, redefinidas para modo oscuro con `@media (prefers-color-scheme: dark)` sobre `:root:not([data-theme="light"])` y tambien en `:root[data-theme="dark"]`; `body` con fondo explicito.
- Scripts externos solo de cdnjs.cloudflare.com, cdn.jsdelivr.net/npm/ o unpkg.com, con version exacta; fuentes solo de Google Fonts; todo lo demas en linea.
- Que funcione en un telefono: margen lateral de 16 px y sin desplazamiento horizontal. Para comprobarlo, captura la pagina dentro de un `iframe` de 360 px (el navegador sin ventana no baja de ~500 px), y da `min-width:0` a los hijos de una grilla con `canvas` para que no la desborden (26 nov 2026).

## Trampas conocidas

- Si la pagina recalcula una formula del worker en JavaScript, imita el `round()` de Python (en un empate va al par: `round(2.5) = 2`, mientras `Math.round(2.5) = 3`) y compara sus resultados con la salida real del codigo (26 nov 2026: la primera pagina, de `ffmpeg_args.py`, lo necesito). Lo mismo con un formato `:.Nf` de Python, que tambien redondea un empate al par: `toFixed` no (88,25 da `88.2` en Python y `88.3` en JS; 26 nov 2026, `pop_tags`).
- Para sacar fotogramas sueltos con FFmpeg y `select`, limita la entrada (`-t` o `d=` en `color=`), no solo la salida con `-frames:v`: si `select` deja pasar menos fotogramas que ese numero, FFmpeg no termina (26 nov 2026, T2.4).
- Para las curvas de volumen de `ebur128` (`framelog=verbose`), corre FFmpeg con `-v verbose`: si no, no imprime ninguna linea por bloque (30 nov 2026, T2.5).
