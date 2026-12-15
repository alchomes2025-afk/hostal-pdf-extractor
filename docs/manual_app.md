<!-- manual: 2026-12-15 -->
# MANUAL_APP — La App de Gestión («Alchomes Manager») de punta a punta

> Este manual lo sirve la propia app (`GET /mobile/manual`), **filtrado por el perfil de quien lo pide**: cada perfil ve solo lo que puede hacer. La fecha y el commit del backend van en la respuesta.
> Si algo de aquí no coincide con lo que responde la app, **fíate de la app** y avísalo en el Buzón (📬).
> Este manual no lleva PIN, claves ni datos de huéspedes. No los añadas. Si cambias una ruta o una pantalla, actualiza este fichero en el mismo commit.

En los ejemplos, `llamar` significa: `python herramientas/ione.py llamar …` (en Mac, `python3`). Se ejecuta desde la carpeta del kit.

---

## 1. Qué es y cómo se identifica quien entra

- El backend vive en Render (`https://hostal-pdf-extractor.onrender.com`). Todas las rutas de la app empiezan por `/mobile/`.
- Es la **única puerta**: la app del móvil y este kit usan las mismas rutas y los mismos permisos. Lo que el servidor no permite a tu perfil no se puede hacer, aunque lo pidas.
- Se entra con un PIN y el servidor devuelve una **sesión firmada que dura 12 horas** (después hay que volver a entrar). El kit la guarda en la carpeta de usuario, en `.hostalfacil`.
- **Ione entra con el PIN de «propietario»**. En un ordenador nuevo el servidor pregunta «¿Ione o Adrián?»; el ayudante lo registra como **Ione**. (Adrián tiene el mismo perfil: el nombre solo cambia lo que se anota.)
- **Límite de intentos:** tras **8 PIN equivocados** desde la misma conexión en 15 minutos, el servidor bloquea *todo* desde esa conexión durante 15 min (incluso el PIN bueno). Por eso no hay que probar PIN «a ver si cuela».
- Propiedades: **ALC Homes San Blas** (el hostal, 5 habitaciones) y **La Casa de la Primavera** (vivienda completa en Gran Alacant). El perfil de propietario ve las dos.

| Qué | Identificador (no secreto) |
|---|---|
| Hostal (propiedad Beds24) | `339751` |
| Casa de la Primavera (propiedad Beds24) | `349341` |
| Habitaciones del hostal | Deluxe `702395`, Doble `702396`, Individuales `702397`, `702398`, `702399` |
| Casa de la Primavera (unidad) | `720841` |

---

## 2. Qué puede hacer cada perfil (resumen)

| Perfil | Quién | Qué ve y hace |
|---|---|---|
| **propietario** | Ione y Adrián | Todo (menos lo que está dicho en «Lo que NO se puede hacer»), incluido gestionar el Buzón. |
| gestor_primavera | Hermann | Calendario y reservas, precios, asistente, finanzas de las dos propiedades, limpieza (incidencias). Sin facturas, sin operativa, sin diagnóstico. |
| gestor | resto de gestores | Calendario, reservas, asistente (sin finanzas, sin Primavera). |
| sustituto | quien sustituya a Ione | Calendario, reservas, asistente (con operativa), Operativa de Gestión, envío de emergencia con PIN de seguridad. **Todo lo que hace queda registrado.** Sin finanzas, sin Primavera. |
| limpieza | limpiadora | Su calendario de ocupado/libre y marcar incidencias de limpieza, un asistente acotado a ese calendario y el Buzón. |

Lo que sigue se adapta a tu perfil: las secciones que no te corresponden no aparecen, y al final hay la lista exacta de rutas que puede usar tu perfil.

---

## 3. Rutas de la app

<!--si: asistente.limpieza-->
Tu asistente (💬 «Preguntar al asistente») responde solo sobre el calendario de La Casa de la Primavera (ocupado/libre, llegadas, salidas e incidencias, sin nombres ni precios) y cómo usar tu pantalla. Para marcar o quitar un día de incidencia, toca el día en tu calendario.
<!--/si-->

Convención: **[L]** solo lectura (puedes usarla libremente) · **[C]** cambia algo real (solo con el «sí» de Ione después de decirle exactamente qué cambia) · **[E]** envía algo fuera (correo, aviso): lo mismo que [C], con más cuidado.

### 3.1 Calendario y datos (lectura)

| Ruta | Qué hace |
|---|---|
| **[L]** `GET /mobile/health` | «¿Está vivo el servidor?». No lleva datos. Si tarda, el servidor estaba dormido (Render): reintenta. |
| **[L]** `GET /mobile/rooms` | Lista de habitaciones. |
| **[L]** `GET /mobile/all-data` | **La ruta principal.** Habitaciones, todas las reservas del año (con nombre, teléfono y correo del huésped), precios por noche, cambios manuales de precio/disponibilidad y bloqueos. Es grande. |
| **[L]** `GET /mobile/check-changes?since=AAAA-MM-DDTHH:MM:SS` | Reservas nuevas, modificadas y **canceladas** desde esa hora (UTC). Sin `since`, la última hora. |
| **[L]\*** `GET /mobile/reload` (también POST) | Obliga al servidor a recargar todo desde Beds24. No cambia datos del hostal, pero es pesado: úsalo solo si sospechas que `all-data` va atrasado. |
| **[L]** `GET /mobile/limpieza/incidencias` | Días en que la limpiadora de la Casa de la Primavera marcó que no puede limpiar: `{dias, rangos}`. |

Ejemplos:
```
llamar GET /mobile/all-data
llamar GET /mobile/check-changes?since=2026-12-14T08:00:00
```

<!--si: asistente.usar|asistente.limpieza-->
### 3.2 Asistente de la app (lectura, salvo los borradores de correo)

`POST /mobile/assistant` — es el mismo asistente de la pestaña 💬 del móvil. **[L]**
Cuerpo: `{"mensajes":[{"role":"user","content":"…"}]}` (si hay seguimiento, se manda la conversación entera; máx. 12 mensajes de 1500 caracteres). Opcional `"pantalla"` (texto de lo que se ve).
Respuesta: `{"ok":true,"respuesta":"…","graficos":[…],"borradores":[…]}`.
Ruta antigua equivalente: `/mobile/finance-chat`.

Con perfil propietario el asistente tiene estas herramientas (hasta 6 rondas por pregunta): `listar_reservas`, `resumen` (ocupación, ingresos, comisiones, RevPAR por canal/habitación/mes/país), `grafico`, `comparar`, `cancelaciones`, `agenda` (llegadas/salidas de un día con el estado del parte), `partes` (estado del parte en RPV, 62 días atrás a 30 adelante), `parte_huesped` (qué decirle a un huésped que no puede hacer el parte), `buscar_huesped` (con correo, nunca teléfono), `historial_mensajes` (¿se envió el enlace de check-in?), `calendario_beds24` y `disponibilidad` (máx. 120 días), `solapes` (reservas que se pisan), `retraso_rpv`, `estado_sistema` (salud de Beds24, RPV, iCal…), `finanzas_mes`, `buscar_operativa`, `buscar_sistema`, `ayuda_asistente`, y para emergencias `preparar_correo_codigos` y `enlace_parte_emergencia` (solo redactan; **nunca envían**).
Topes: listados 25, agenda 30, partes 40, disponibilidad 120 días, gráficos 3.

Cuándo usarlo: cuando Ione pregunte algo de reservas, ocupación, partes, solapes, finanzas… es lo más rápido y trae las cifras ya calculadas. Para contrastar o cuando necesites el dato crudo, usa `all-data`.
Ejemplo (en Windows pon el cuerpo en un fichero):
```
llamar POST /mobile/assistant @pregunta.json
# pregunta.json → {"mensajes":[{"role":"user","content":"¿Qué llegadas hay mañana y cómo van los partes?"}]}
```
El asistente usa un modelo de lenguaje externo (Groq): **no le metas datos personales innecesarios** en las preguntas (usa «la reserva de mañana en la Deluxe» mejor que nombres y teléfonos cuando puedas).
<!--/si-->

<!--si: finanzas.primavera|finanzas.hostal-->
### 3.3 Finanzas (lectura)

| Ruta | Qué hace |
|---|---|
| **[L]** `GET /mobile/finance?propertyId=339751&month=2026-11[&costes=auto\|reales\|estimados]` | Informe del mes de una propiedad: reservas, ingresos brutos, comisiones de canales, netos, ocupación, desglose por canal, y rentabilidad estimada. Una reserva que cruza dos meses se reparte por noches. `propertyId`: `339751` hostal, `349341` Primavera. |
| **[L]** `POST /mobile/finance/desglose` | Reparto de la comisión de gestión entre personas. **Pide un PIN propio** (`pin_desglose`) que no debes manejar: **esto solo desde el móvil** (Ione lo hace en la app, botón 🔒 Desglose). Tras 5 fallos se bloquea una hora. |

Nota: las cifras de rentabilidad son **estimaciones** (costes fijos aproximados). Dilo siempre.
<!--/si-->

<!--si: finanzas.facturas-->
### 3.4 Facturas y Asesor Contable (solo propietario)

Rutas `/mobile/facturas/...`: `""` (listar), `config`, `conectar`, `leer`, `guardar`, `editar`, `eliminar`, `original`, `conocidas`, `meses`, `extracto`, `cotejar`, `asesor/estado`, `asesor/respuestas`, `resumen-trimestral`, `resumen-trimestral/hoja`.
- Leer (`GET`) es seguro. `leer`, `extracto` y `cotejar` suben o analizan documentos (lectura con IA, Google Drive): **para esto es mejor el móvil**, porque hay que adjuntar la foto o el PDF.
- `guardar`, `editar`, `eliminar`, `extracto`, `resumen-trimestral/hoja` **cambian datos o escriben en Drive** → [C].
- Contienen datos económicos de la empresa: no los copies fuera.
<!--/si-->

<!--si: reservas.escribir-->
### 3.5 Reservas y bloqueos (cambian cosas reales: [C])

Todas piden confirmación expresa de Ione y, antes, **comprobar** (lista las reservas afectadas y enséñaselas). Estos cambios se escriben en **Beds24** y se propagan a Booking, Airbnb, Holidu… Dile a Ione si hay riesgo de sobreventa.

| Ruta | Cuerpo (JSON) | Notas y límites |
|---|---|---|
| `POST /mobile/create-booking` | `name`, `phone`, `email`, `roomId`, `arrival` (AAAA-MM-DD), `departure`, `price` (> 0) — **todos obligatorios** | Valida correo y teléfono. Antes de crear **comprueba en vivo** contra Beds24 que la habitación no esté ocupada (evita sobreventa) y rechaza si lo está. Salida posterior a la entrada. |
| `POST /mobile/edit-booking` | `bookingId` + lo que cambie: `arrival`, `departure`, `roomId`, `name`, `phone`, `email` | Solo envía lo que cambia. Mismas validaciones. |
| `POST /mobile/cancel-booking` | `bookingId` | Cancela la reserva en Beds24. **No se puede deshacer desde aquí.** Sirve para reservas y para bloqueos. |
| `POST /mobile/block-dates` | `roomId`, `from`, `to`, `reason?` | Bloquea creando una **reserva ficticia** («Fecha bloqueada»). `to` posterior a `from`. **Los bloqueos se hacen solo aquí o en Beds24, nunca en Holidu.** |
| `POST /mobile/unblock-dates` | `bookingId` (del bloqueo), `from`, `to` | Libera un rango de noches de un bloqueo (todo, un extremo o el medio). Solo vale para bloqueos, no para reservas de huéspedes. |
| `POST /mobile/update` | `roomId`, `from`, `to`, y `price1` y/o `numAvail` | Cambia el **precio** y/o la **disponibilidad** de unas noches. Es lo que hace «Editar precio». |

Todas aceptan además `userName` y `deviceId` (opcionales) para el registro de actividad: usa `"userName":"Ione"`.

Ejemplo (cambio real → solo tras el «sí» de Ione):
```
llamar POST /mobile/block-dates @bloqueo.json
# bloqueo.json → {"roomId":702397,"from":"2026-12-20","to":"2026-12-23","reason":"Reparación","userName":"Ione"}
```
<!--/si-->

<!--si: emergencia.enviar-->
### 3.6 Emergencias (envían correo al huésped: [E])

| Ruta | Qué hace |
|---|---|
| `POST /mobile/assistant/preparar-codigos` | `{reserva, email, idioma}` → devuelve el **borrador** del correo con los códigos de acceso. **Contiene los códigos: enséñalo a Ione, no lo copies a ningún sitio ni lo guardes.** |
| `POST /mobile/assistant/enviar-codigos` | Envía ese correo al huésped. **Máx. 10 al día.** Se registra. El propietario no necesita PIN de seguridad. |

Reglas: solo si Ione lo pide expresamente, con la reserva y el correo del huésped **confirmados por ella**, y tras enseñarle quién recibirá qué. El servidor **no envía a alias de Booking/Airbnb** (esos correos rebotan): para esos huéspedes hay que usar la mensajería de la plataforma, que esta app aún no hace.
<!--/si-->

<!--si: sistema.diagnostico-->
### 3.8 Diagnóstico y mantenimiento (solo propietario; **no los uses sin que Ione lo pida y siempre avisando**)

`GET /mobile/token-status`, `/mobile/logs`, `/mobile/debug-overrides`, `/mobile/debug-bookings`, `/mobile/diag-registro-completado`, `/mobile/test-sync`, `/mobile/facturas/diag-ia` son de **lectura técnica** (pueden mostrar datos de huéspedes: sé prudente).
**Envían algo o cambian datos, NO los llames:** `/mobile/test-whatsapp`, `/mobile/test-email` (mandan mensajes de prueba), `/mobile/fix-zero-prices` y `POST /mobile/set-booking-price` (tocan precios). Son cosa de Adrián.
<!--/si-->

### 3.9 Buzón de sugerencias, incidencias y novedades (todos los perfiles)
Botón 📬 de la app. Sirve para contar un **fallo, una mejora o una duda** y para leer las **novedades** (mejoras y reparaciones ya desplegadas). No escribas datos de huéspedes ni códigos: se rechazan.
- `POST /mobile/buzon` `{tipo: fallo|mejora|duda, texto, pantalla?}` — deja una entrada. El perfil y el nombre los pone el servidor. Tope: 5 por hora y 15 por día por persona.
- `GET /mobile/buzon` — tus entradas con su estado (nuevo, en curso, hecho, descartado) y la respuesta.
- `GET /mobile/buzon/novedades[?no_leidas=1]` — las novedades que van dirigidas a tu perfil, con `leida` por persona; `POST /mobile/buzon/novedades/leer` `{ids?}` las marca como leídas. **Al empezar una sesión, lee las no leídas y cuéntaselas a la persona.**
<!--si: buzon.gestionar-->
- Solo propietario: `GET /mobile/buzon?todas=1`, `POST /mobile/buzon/estado` `{id, estado?, respuesta?}` y `POST /mobile/buzon/novedades` `{tipo: mejora|reparacion, titulo, texto, perfiles?, entrada_id?, avisar?}` para publicar una novedad (la entrada origen pasa a «hecho»).
<!--/si-->

---

## 4. Operativa, base de conocimiento, Entrenamiento e Historial

<!--si: operativa.entrenamiento-->
### 4.1 La base de conocimiento (BC)
Es lo que sabe la app sobre «cómo se lleva el puesto de gestora». Cada **entrada** tiene:

| Campo | Qué es |
|---|---|
| `id` | Opcional al crear (se genera). Al **editar**, se manda el mismo `id`. |
| `tipo` | `tarea` (tareas diarias, con pasos) · `faq` (preguntas de huéspedes) · `telefono` (contactos) · `escalado` (a quién avisar según el problema) · `proceso` (otros procedimientos: llamadas, vending, plataformas…) · `sistema` (cómo funciona el sistema; solo para los perfiles que indiques). |
| `titulo` | 2–120 caracteres. |
| `contenido` | Hasta 8000 caracteres. (El asistente lee solo los primeros **1500** de cada entrada: pon lo importante al principio y mantén cada entrada corta y centrada en un tema.) |
| `etiquetas` | Palabras clave (hasta 15). La búsqueda puntúa: título ×3, etiquetas ×2, contenido ×1. Pon las palabras que usaría la sustituta. |
| `orden` | Número para ordenar las tareas del día (por defecto 1000). |
| `propiedad` | `""` (vale para todo), `"hostal"` o `"primavera"`. Lo de Primavera solo lo ven quienes tienen acceso a esa propiedad. |
| `estado` | `borrador` (nadie lo usa) o `aprobado` (**solo lo aprobado lo usa el asistente y lo ven los sustitutos**). |
| `perfiles` | **Solo para `tipo = sistema`** y obligatorio: lista de perfiles que lo ven (`propietario`, `sustituto`, `gestor`, `gestor_primavera`…). Se rechazan textos con PIN o claves, números de 4–6 cifras, cadenas largas y enlaces con token; los teléfonos y correos, salvo en `telefono`. |

**Quién ve qué:** las entradas `tarea`, `faq`, `telefono`, `escalado` y `proceso` aprobadas las ven el **sustituto** y el propietario en la pestaña «Operativa» y el asistente las usa con `buscar_operativa`. Las `sistema` solo salen con `buscar_sistema` a los perfiles de su campo `perfiles`, y **no** aparecen en la pestaña Operativa. Una entrada `primavera` no la ven perfiles sin acceso a Primavera.

⚠️ **Importante:** el servidor aplica un filtro anti-secretos a **todos** los tipos de entrada (PIN, códigos de puerta, claves, tokens, enlaces con token): lo rechaza al crear o editar. Solo `telefono` admite teléfonos y correos (proveedores). Aun así, no los intentes: remite a la función de la app («los códigos se envían desde el asistente»). `GET /mobile/operativa/kb` devuelve además `sospechosas`: las ya guardadas que hoy no pasarían el filtro.

Rutas (solo propietario):

| Ruta | Qué hace |
|---|---|
| **[L]** `GET /mobile/operativa/kb` | **Todas** las entradas (borradores y aprobadas) con su `id`, y la lista de tipos. Úsala **antes de crear nada** para no duplicar. |
| **[L]** `GET /mobile/operativa/indice` | Lo aprobado agrupado por tipo (solo `id` y `titulo`) — lo que ve la sustituta. |
| **[L]** `GET /mobile/operativa/entrada?id=` | Una entrada aprobada completa. |
| **[C]** `POST /mobile/operativa/kb` | Crea o actualiza: `{id?, tipo, titulo, contenido, etiquetas, orden, estado, propiedad, perfiles?}`. Con el mismo `id` **sobrescribe** la entrada (manda todos los campos). `estado:"aprobado"` la publica. |
| **[C]** `POST /mobile/operativa/kb/borrar` | `{id}`. Borra para siempre. |
| **[C]** `POST /mobile/operativa/kb/importar-sistema` | Carga como **borrador** las entradas de sistema ya redactadas por el equipo. No pisa nada; Ione aprueba una a una. |

Flujo recomendado para Ione: **tú redactas → se lo enseñas → ella corrige → con su «ok» la guardas.** Guarda primero como `borrador` si ella quiere releerla en el móvil (Operativa → «📚 Base de conocimiento»), o directamente `aprobado` si ella dice «ok, publícala». Tras guardar, vuelve a leer con `GET /mobile/operativa/kb` para comprobar.

### 4.2 Entrenamiento (la entrevista de la app)
Pestaña «🎙 Entrenamiento» del móvil: una IA entrevista a Ione, **una pregunta cada vez**, sobre 10 temas (tareas del día a día, limpieza, reservas, llamadas, vending, plataformas, preguntas frecuentes, teléfonos, escalado administrativo, escalado técnico) más «otras cosas». Todo lo que recoge se guarda como **borrador** (un tema ya aprobado no se pisa: se propone una «revisión» aparte). Se revisa y aprueba en la Base de conocimiento. Rutas (propietario): `GET /mobile/entrenamiento/temas` **[L]** (qué hay recogido por tema), `GET /mobile/entrenamiento/sesion?tema=` **[L]**, `POST /mobile/entrenamiento/mensaje` `{tema, texto, sesion_id?}` **[C]** (cada turno puede crear borradores; máx. 120 mensajes por hora). El Entrenamiento y tu entrevista hacen el mismo trabajo: **no los mezcles para el mismo tema sin avisar a Ione**; mira antes `temas` para saber qué hay ya.
<!--/si-->

<!--si: operativa.ver-->
### 4.3 Operativa de Gestión (lo que ve la sustituta)
Pestaña «📋 Operativa»: botón del asistente de operativa, **tareas diarias** en botones, y secciones de escalado, teléfonos, preguntas frecuentes y otros procedimientos. Todo sale de la BC, **solo lo aprobado**. El asistente de la sustituta, si no encuentra algo, dice «eso todavía no está recogido, consúltalo con Ione» y no inventa: cada hueco que cubras es una consulta menos para Ione.
<!--/si-->

<!--si: operativa.historial-->
### 4.4 Historial de sustitución (solo propietario)
Todo lo que hace quien sustituye a Ione (PIN del sustituto) lo registra **el servidor**: entradas, calendario abierto, cada pregunta al asistente con su respuesta, tareas consultadas, reservas creadas/modificadas/canceladas, bloqueos, envíos de emergencia (correo enmascarado) y escalados. Se conserva 12 meses.
- **[L]** `GET /mobile/historial-sustitucion?sustituto=&dia=AAAA-MM-DD&tipo=&limite=` (límite 1–1000, por defecto 300). Tipos: `acceso`, `calendario`, `consulta_asistente`, `tarea_consultada`, `reserva_consultada`, `reserva_creada`, `reserva_modificada`, `reserva_cancelada`, `bloqueo`, `emergencia`, `escalado`, `boton`.
- **[L]** `POST /mobile/historial-sustitucion/preguntar` `{pregunta}` — «¿qué hizo ayer?» (máx. 60 preguntas por hora).
<!--/si-->

---

## 5. Lo que la app hace sola (y que conviene saber)

- **Resúmenes** por aviso a las 08:00 y a las 23:00 (WhatsApp/Telegram/correo de aviso a Ione y Adrián) con llegadas, salidas y estado de los partes.
- **Vigilancia** continua (watchdog): partes pendientes, reservas que no llegan a RPV, calendario iCal caído, etc., y avisos por WhatsApp/Telegram.
- **Parte de viajeros (RPV):** RPV importa las reservas de Beds24 por **tandas** (más o menos a las ~9, ~13 y ~22 h) — una reserva recién creada puede tardar horas en aparecer y eso es normal. Si pasa de 6 h (llegada hoy o mañana) o 24 h sin aparecer, se considera anomalía. El botón «Actualizar reservas» del panel de RPV importa al momento (no existe por API). «Listo» = `parte_completado`.
- **Nadie recibe el código de la puerta sin el parte hecho** (la web de check-in lo comprueba en RPV).
- **No se envían correos a alias de Booking/Airbnb** (rebotan).
- Los **bloqueos** son reservas ficticias («Fecha bloqueada»). Se reconocen por el nombre, el correo ficticio o el estado.

---

## 6. Lo que SOLO se puede hacer desde el móvil (no hay ruta, o no debe usarse desde aquí)

- Ver el **calendario visual**, tocar días, hacer zoom y moverse por los meses.
- El **desglose de la comisión de gestión** (necesita su PIN propio, que no se escribe aquí).
- **Subir facturas** con foto/PDF (cámara, archivo) y el flujo del Asesor Contable con adjuntos.
- El botón **🚨 de emergencia** con su flujo completo en pantalla (el borrador sí se puede preparar con el asistente).
- **Entrar por primera vez** con el PIN en el móvil.
- Cualquier cosa que pida **escribir un PIN o una clave**: se hace en la app o en la terminal del ayudante, nunca en el chat.

## 7. Lo que NO se puede hacer (con este kit)

- **Tocar el código, el servidor, Render, Beds24, RPV o Firestore directamente.** Solo hay rutas `/mobile/*` con tu sesión.
- **Cambiar PIN, perfiles o permisos**, ni ver los PIN de nadie.
- **Mandar mensajes a huéspedes por WhatsApp, por Booking o por Airbnb** (la app no tiene esa ruta; solo el correo de códigos de emergencia).
- **Arreglar un fallo de la app.** Se anota y se manda a Adrián (ver `BUZON.md`).
- **Ver datos fuera de lo que el servidor devuelve**: p. ej. teléfonos de huéspedes con el asistente (solo `all-data` los trae; no los uses ni copies sin necesidad).
- **Sacar datos de huéspedes a servicios externos** (documentos de Google, correo, otros chats…). Se queda en esta conversación.
- Crear reservas con precio 0, o editar reservas del pasado «para limpiar»: no lo hagas.

---

## 8. Errores habituales

| Respuesta | Qué significa |
|---|---|
| «Vuelve a entrar.» (del ayudante) | La sesión caducó (12 h) o falta. hay que entrar de nuevo. |
| `401 PIN incorrecto` | Sesión no válida o caducada (si te ocurre sin haber caducado, el servidor se reinició: entrar de nuevo). |
| `403 No tienes permiso…` | Tu perfil no puede con esa ruta. No busques rodeos. |
| `429 Demasiados intentos / peticiones` | Límite alcanzado (PIN, envíos de códigos, mensajes). Espera lo que diga. |
| `500 No se pudo cargar datos de Beds24` | Beds24 no responde. Reintenta en un rato y, si persiste, avisa a Adrián. |
| Tarda mucho la primera vez | Render duerme el servidor si no se usa; la primera petición lo despierta (hasta ~1 minuto). |
