# Finanzas · Telegram → Notion

Sistema personal de **gastos, ingresos, presupuesto, patrimonio y metas de ahorro**.

```
Tú escribes en Telegram "45 almuerzo"  →  bot  →  Notion (base Movimientos)
                                               ↓
                      todos los días 21:30 · domingos 20:00 · día 1 de cada mes
                                               ↓
                 resumen en Telegram  +  fila en la base Resúmenes de Notion
```

Todo vive en el **mismo Notion de Core Forever**, en una página aparte llamada **Finanzas**, y usa la
misma integración (el mismo `NOTION_TOKEN`). El bot de Telegram es **nuevo**, separado de los otros.
Corre en el mismo servidor que Core Forever. Solo usa `requests`, `python-dotenv` y `openpyxl` (este
último, para importar la hoja de 2025).

## Qué hay en Notion

Debajo de la página **Finanzas**, `setup_notion.py` crea cinco bases:

| Base | Qué guarda |
|---|---|
| 💸 **Movimientos** | cada gasto, ingreso, ahorro o inversión: descripción, tipo, categoría, grupo (necesidad/deseo), monto, moneda, tipo de cambio, **monto en soles**, medio de pago, fecha |
| 🧾 **Presupuesto** | tope mensual por categoría |
| 🏦 **Patrimonio** | cuentas, inversiones, cripto, auto, depa (activos) y tarjetas y préstamos (pasivos), con su valor actual |
| 🎯 **Metas** | objetivo, ahorrado y avance (auto, depa, fondo de emergencia…) |
| 📊 **Resúmenes** | una fila por día, semana y mes: ingresos, gastos, ahorro, balance, tasa de ahorro, % necesidades / deseos, patrimonio neto, principales gastos y alertas |

En Notion puedes armarte vistas encima de estas bases: tablero por categoría, gráfico de gastos por mes
(Notion tiene vistas de gráfico), calendario de movimientos, etc. Si editas un movimiento a mano en
Notion, el siguiente resumen ya lo toma.

## Cómo se usa (Telegram)

### Con formulario, como los Google Forms "Gastos 2025" e "Ingresos 2025"

Toca **➖ Gasto**, **➕ Ingreso** o **🐷 Ahorro** en el menú (o escribe `/gasto`, `/ingreso`, `/ahorro`,
`/inversion`). El bot pregunta una cosa por mensaje, con botones:

| Formulario | Preguntas |
|---|---|
| Gasto | fecha · de qué cuenta sale (el banco, la billetera, el efectivo) · crédito o débito y en cuántas cuotas (solo si es tarjeta) · categoría · moneda · descripción · importe |
| Ingreso | fecha · a qué cuenta entró · categoría (Facebook, Freshtunes, Routenote, Criptomonedas, Ventas…) · moneda · descripción · importe |
| Ahorro | fecha · meta (de la base Metas) · medio de pago · moneda · importe |
| Inversión | fecha · categoría · medio de pago · moneda · descripción · importe |

Al final muestra el resumen con **Guardar**, **Corregir** (vuelves a cualquier pregunta) y **Cancelar**. Nada se
guarda hasta tocar Guardar. **El formulario aguanta un reinicio del servidor**: queda guardado en
`data/formularios.json`, así que si el bot se actualiza mientras lo estás llenando (pasa cada vez que se sube
un cambio), al tocar el siguiente botón sigue donde iba. Antes se perdía: el bot le quitaba los botones a la
pregunta y quedaba en pantalla muda, como trabada. Un formulario a medio llenar de otro día no revive. Lo último que elegiste en cada pregunta sale primero la próxima vez (si siempre pagas
con T-Bank, T-Bank queda arriba). Las monedas son PEN, RUB, USD y EUR; todo se suma en soles con el tipo de
cambio de `/tc`.

En la pregunta de la fecha, además de **Hoy**, **Ayer** y **Anteayer** hay un botón **📅 Otra fecha** para anotar
algo de cualquier día pasado (un gasto que olvidaste cargar, por ejemplo): lo toca y el bot pide que la escribas
(`15/09` o `15/09/2025`, con año si no fue este). También se puede escribir la fecha directo, sin tocar el botón.

En el gasto, **la primera pregunta es de qué cuenta sale la plata** (*🏦 ¿De qué cuenta sale?*: Interbank, BCP,
Yape, Plin, Falabella, Efectivo…). Antes había antes otra pregunta, *«🗂 ¿A qué cuenta va?»* con Gastos / Salud /
Inversión / Educación, heredada del Google Form de 2025. Se quitó el 09/10/2026: en una app de finanzas
«cuenta» se lee como *cuenta de banco*, así que ahí se esperaban Interbank o BCP y no aparecían. Tampoco hacía
casi nada (Salud y Educación ya son categorías, y la inversión tiene su propio `/inversion`).

La columna `Cuenta` de Movimientos sigue existiendo y los gastos nuevos la guardan como «Gastos»; las filas de
la hoja de 2025 con cuenta **Inversión** se siguen contando como inversión y no como gasto.

### O rápido, escribiendo como hablas

| Mensaje | Queda como |
|---|---|
| `45 almuerzo` | gasto · Restaurantes y cafés · S/ 45 |
| `1200 rub pyaterochka tbank` | gasto en rublos · Supermercado · T-Bank |
| `12.50 taxi yape ayer` | gasto · Movilidad · Yape · fecha de ayer |
| `netflix 44.90` | gasto · Suscripciones |
| `+1943 usd facebook` | ingreso en dólares · Facebook |
| `ahorro 500 emergencia` | ahorro, y suma S/ 500 a la meta "Fondo de emergencia" |
| `120 zapatillas falabella credito` | gasto a crédito: además suma S/ 120 a la deuda "Banco Falabella" (tarjeta y préstamo juntos) |

En el formulario de gasto, si eliges un banco o tarjeta (Falabella, T-Bank, OH, Interbank, BBVA, BCP,
SIP, Sberbank) el bot pregunta **¿Crédito o débito?**. Si es crédito, el gasto cuenta como gasto
y además se suma a la deuda de esa tarjeta en **Deudas** (si no existe, la crea: "Tarjeta BBVA"). Cuando
pagas la tarjeta usas `/pago`, que baja la deuda sin contar otro gasto. Deshacer el gasto también la descuenta.

Después de guardar (por formulario o rápido) aparecen dos botones: **Cambiar categoría** y **Deshacer**. Si el
gasto hace que una categoría pase del 80% o del 100% de su presupuesto, te avisa en ese mismo momento.

| Comando | Qué hace |
|---|---|
| `/hoy` `/ayer` `/semana` `/mes` | resumen del periodo (con comparación contra el anterior) |
| `/presupuesto` | cuánto llevas de cada categoría, con barra y semáforo |
| `/presupuesto comida 800` | fija el tope mensual de una categoría |
| `/patrimonio` | lo que tienes, lo que debes y tu patrimonio neto |
| `/activo Interbank 5200` · `/activo Binance 800 usd` · `/activo Auto 45000` | crea o actualiza un activo |
| `/deuda Tarjeta Falabella 1200` · `/deuda Préstamo BCP 15000` | crea una deuda o actualiza su saldo (base **Deudas**) |
| `/deudas` | cuánto debes, a quién, tasa, cuota y cuánto llevas pagado |
| `/pago Falabella 300` · `/pago Juan 50 usd` | registra un pago: baja el saldo; en 0 la marca como pagada |
| 💳 Deudas → **💸 Pagar …** (o `/pago` solo) | lo mismo con botones: eliges la deuda, cuánto (la cuota, todo u otro monto) y de qué cuenta salió el dinero, que también baja |
| `/metas` · `/meta Auto 100000` | ver metas / crear o cambiar el objetivo |
| `/consejos` | qué mejorar según tus números del mes |
| `/metodos` | formas de manejar tu dinero (50/30/20, págate primero, sobres, base cero, deudas) |
| `/tc 3.72` · `/tc eur 4.05` · `/tc rub 0.046` | tipo de cambio para lo que anotes en dólares, euros o rublos |
| `/ultimos` · `/deshacer` | últimos 10 movimientos, numerados / borra el último |
| `/corte Falabella 10` | el día que cierra el estado de cuenta de esa tarjeta |
| `/comparar` | este mes contra el pasado: totales, balance y en qué categorías cambió, con los dos meses cortados el mismo día |
| `/buscar farmacia` · `/buscar uber mes` | busca en todo el historial por descripción, categoría o medio de pago; da el total, el promedio y la lista. Con `mes`, `semana` o `año` busca solo en ese periodo |
| `/gasto` `/ingreso` `/ahorro` `/inversion` | abre el formulario; con texto después (`/gasto 45 almuerzo`) anota directo |
| `/reloj` | botones de **15 min** a **8 horas**, **Otro** para cualquier tiempo, o sin tope; eliges uno, escribes qué vas a hacer y avisa al llegar |
| `/reloj facebook 45` | lo mismo escrito de una vez, si prefieres no tocar botones |
| `/reloj fin` · `/reloj corta` | cierra el bloque (dice cuánto tomó y tu promedio) / lo cancela sin guardar |
| `/reloj` · `/reloj tareas` | qué está corriendo / cuánto te toma cada tarea en promedio |
| `/pomodoro` | atajo: un bloque de 25 minutos (`/pomodoro 50` para otro largo) |

## Fecha de corte de las tarjetas

Una tarjeta cierra su estado de cuenta un día fijo del mes (el **corte**) y se paga unos días después. Lo que
compras **después** del corte no entra en ese estado: se paga un mes más tarde. Dile al bot cuándo cierra cada
tarjeta y deja de adivinar:

```
/corte Falabella 10
```

El día de pago sigue en la columna `Día de pago` de **Deudas** en Notion (o lo pones al crear la deuda). Con
los dos datos:

- al anotar una compra a crédito el bot te dice **🗓 Entra en el estado de cuenta que cierra el 10/11 y se
  paga el 30/11**;
- la **primera cuota** de una compra en cuotas cae donde de verdad cae: si compras antes del corte, este mes;
  si compras después, el siguiente. Sin fecha de corte el bot asume lo de siempre (el mes que viene);
- `/deudas` muestra `cierra el día 10 · paga el día 30`, y si una tarjeta no tiene corte te lo pide.

## Compras en cuotas

Las tarjetas peruanas dejan pagar en cuotas, y antes el bot anotaba la compra entera de golpe y no sabía
que eran varios pagos. Ahora se lo dices al anotar:

```
300 sofá falabella 6 cuotas
1200 tv falabella credito 12 cuotas sin intereses
```

Con «cuotas» ya no hace falta escribir «credito»: en cuotas solo se puede comprar a crédito, así que el bot
lo asume. En el formulario de `/gasto`, después de elegir **Crédito** aparece la pregunta **¿En cuántas
cuotas?** con *Un solo pago · 3 · 6 · 9 · 12 · 18 · 24 · 36*.

Qué hace con eso:

- la compra entera se le suma a la deuda de la tarjeta, como siempre (eso es lo que debes);
- **la cuota mensual de la tarjeta la calcula el bot sumando las cuotas que están corriendo**, y la usa en
  `/deudas`, en `/plan` y en el botón *Cuota* al pagar. La primera cuota cae el mes siguiente a la compra, o
  el mismo mes si ya le dijiste cuándo cierra la tarjeta (ver arriba, `/corte`);
- en `/deudas`, debajo de la tarjeta sale cada compra: `🧾 Tv · cuota 3 de 12 · S/ 100.00 al mes`;
- cuando una compra termina de pagarse, **deja de contar sola**: la cuota baja sin que toques nada, porque
  sale de los movimientos y no de un número guardado.

La columna `Cuota mensual` de Notion **no se toca**: sigue siendo tuya, para ponerle un monto fijo a mano a
un préstamo (SIP) o a una tarjeta. El bot la usa cuando esa deuda no tiene compras en cuotas.

## Corregir o borrar un movimiento ya anotado

Debajo de cada cosa que anotas quedan los botones **🏷 Cambiar categoría** y **↩️ Deshacer**, pero solo sirven
para lo último. Para uno de antes, `/ultimos` los lista **numerados** con un botón por número: lo tocas y
salen **✏️ Cambiar monto**, **🏷 Cambiar categoría** y **🗑 Borrar**.

Lo importante es que el bot **deshace también lo que ese movimiento movió**, no solo la fila:

- el saldo del banco vuelve a lo que era (y si cambias el monto, se ajusta a la diferencia);
- una compra a crédito se le resta a la deuda de la tarjeta;
- un ahorro que fue a una meta se le resta a la meta **si se anotó desde que el bot está prendido**; si es
  más viejo, el bot te avisa que la meta la bajes a mano, porque en la fila no queda anotado a qué meta fue.

Funciona igual después de reiniciar el servidor: lo que no recuerda, lo reconstruye con el medio de pago de
la fila. Ojo con un caso: si un Yape salió de BCP y lo cambiaste con el botón *🔁 Salió de BCP*, eso no queda
guardado en la fila, así que al borrarlo mucho después el bot le devuelve la plata a Interbank. El mensaje
siempre dice a qué cuenta se la devolvió, y lo corriges con `/activo`.

## Cálculos

- **Tres monedas**: los totales salen en soles, dólares y rublos (`S/ 1,000.00 · $ 295.86 · ₽ 23,364`), con el
  tipo de cambio del día.
- **Tipo de cambio automático**: el bot baja el del día de internet (open.er-api.com, y de respaldo
  fawazahmed0/currency-api) cada 6 horas; cada movimiento guarda el que se usó, así lo anotado antes no
  cambia. `/tc` lo muestra; `/tc 3.38` o `/tc rub 0.0428` lo fija a mano (por ejemplo, el de tu banco) y
  `/tc auto` vuelve a automático. Sin internet usa `TC_USD`, `TC_EUR` y `TC_RUB` del `.env`. En Notion, Movimientos tiene `Monto S/`, `Monto USD` y `Monto RUB`; Deudas tiene
  `Saldo S/`, `Saldo USD` y `Saldo RUB`.
- **El bot nunca se queda mudo por el tipo de cambio**: lo baja en los ratos libres, entre mensaje y
  mensaje, así que tu mensaje se contesta al toque aunque la página del tipo de cambio esté caída o lenta.
  Si no contesta en 5 segundos, el bot deja de esperarla y usa el de respaldo del `.env`.

- **Balance** = ingresos − gastos. El **ahorro y la inversión no cuentan como gasto**: son lo que haces con
  el balance. (En la hoja de 2025 el ahorro se sumaba como gasto y por eso el presupuesto marcaba 1145%.)
- **Tasa de ahorro** = balance ÷ ingresos. Meta sana: 20% o más.
- **50/30/20**: cada categoría de gasto es *necesidad* (vivienda, servicios, supermercado, transporte,
  salud, educación, negocio…) o *deseo* (restaurantes, bares, suscripciones, ropa, viajes…). El resumen
  semanal y el mensual muestran qué parte se fue en cada grupo.
- **Presupuesto**: se mide siempre contra lo que va del mes y se compara con cuánto del mes ya pasó
  (ir al 60% del presupuesto el día 10 es una alerta; el día 25, no).
- **Patrimonio neto** = activos − deudas, en soles. Queda registrado en cada resumen, así ves su evolución.
- **Fondo de emergencia**: efectivo y bancos ÷ gasto de un mes normal (el mes pasado). Lo recomendable son 3 a 6 meses.
- **Gastos hormiga**: los de menos de S/ 20; si son muchos y pesan más del 10%, te avisa.
- **Categorías que cambiaron de nombre** (13/10/2026): *Comida y restaurantes* ahora es
  **Restaurantes y cafés**, y *Chatarra y golosinas* ahora es **Golosinas**. Lo que ya estaba
  guardado en Notion conserva el nombre viejo, pero el bot lo cuenta en la categoría nueva: los
  resúmenes, el presupuesto y `/comparar` siguen mostrando una sola línea, no dos.

## Cuentas y "págate primero"

- **Saldos de las cuentas**: en Patrimonio, cada cuenta de dinero (Activo · Efectivo y bancos) se reconoce
  por el nombre del banco y la moneda: medio *Interbank* + USD → "Interbank dólares". Un **ingreso** suma al
  saldo de la cuenta donde entró; un **gasto** con débito o efectivo lo resta; un gasto **a crédito** no toca
  la cuenta (va a la deuda de la tarjeta). Deshacer lo revierte. Si la cuenta no existe, el bot sugiere
  crearla con `/activo T-Bank 25000 rub` y el saldo de hoy. **Plin** y **Yape** salen de la
  cuenta de Interbank (el medio queda guardado como Plin o Yape). Si un Yape salió de BCP, toca
  *🔁 Salió de BCP* debajo del gasto y el bot mueve el descuento a esa cuenta.
- **🏧 Retirar efectivo** (botón del menú o `/retirar`): eliges la cuenta del banco y escribes cuánto sacaste.
  Baja esa cuenta y sube la cuenta **Efectivo** de la misma moneda ("Efectivo", "Efectivo dólares",
  "Efectivo rublos"; se crea sola la primera vez). No es un gasto: tu patrimonio no cambia. Cuando pagas con
  medio *Efectivo*, se descuenta de ahí. El botón *Deshacer retiro* devuelve la plata al banco.
- **Págate primero**: después de cada ingreso el bot pregunta *¿Separas algo para ahorro?* con botones
  10% · 20% · otro monto · no esta vez, y luego la meta (o ahorro general). El ahorro no sale de la
  cuenta: es una parte del dinero que queda marcada para esa meta.

## Presupuesto mensual, anual y gastos fuera del presupuesto

- Cada categoría puede tener tope **mensual** (`/presupuesto suscripciones 100`) y tope **anual** para lo que se
  paga una vez al año (`/presupuesto suscripciones anual 600`). En Notion: columnas `Mensual S/` y `Anual S/`.
- Un pago anual se marca tocando **Anual** en el formulario (solo pregunta en categorías con tope anual) o con la
  palabra *anual*: `120 icloud anual`. Cuenta contra el tope anual y no infla el mes. En Movimientos queda
  `Frecuencia = Anual`.
- **⚠️ Fuera del presupuesto**: un gasto en una categoría sin tope (o un pago anual sin tope anual). Las del día a
  día sin tope no se marcan si hay `/limite`, porque ya las controla el límite. Se avisa al anotarlo y el resumen
  semanal y mensual lista lo imprevisto con su total.

## Recordatorios, proyección, plan de deudas, ingresos y gráfico

- **Recordatorios** (base 🔔 Recordatorios: nombre, día del mes, tipo Pago/Deuda/Retiro/Otro, monto, moneda,
  categoría, deuda). `avisos.py` corre cada mañana (`finanzas-avisos.timer`, 09:00) y avisa lo que toca hoy con
  botones: **Pagado** (Pago con monto: anota el gasto), **Pagar** (Deuda: registra la cuota y pregunta de qué cuenta
  salió), **Hecho** (Retiro/Otro) y **Mañana** (pospone un día). El día 30/31 cae en el último día de los meses
  cortos. `/pagos` lista todo el mes con lo hecho y lo pendiente.
- **Proyección** (`/proyeccion`, en `/start` y en los resúmenes): cómo cierras el mes si no entra más dinero
  = lo que entró − lo gastado − lo ahorrado − pagos fijos pendientes − día a día de los días que quedan.
- **Plan de deudas** (`/plan`, `/plan 300 usd`): mes en que terminas pagando solo las cuotas y con dinero extra;
  las cuotas liberadas pasan a la siguiente; el extra va a la de más interés (o a la más chica).
- **Ingresos por fuente** (`/ingresos`): cada fuente en los últimos 6 meses, este mes contra el anterior.
- **Gráfico** (`/grafico` y cada domingo con el resumen): imagen de los gastos de la semana por categoría, hecha
  por quickchart.io (gratis, sin clave; recibe solo los nombres de categoría y los montos).
- **Aviso de tipo de cambio**: con los avisos de la mañana, si el dólar está 3% o más por encima o por debajo de
  su promedio de 30 días (en rublos y en soles).

## Suscripciones

Base **Suscripciones** en Notion (nombre, monto, moneda, cada cuántos meses, próximo pago). Al anotar un gasto de
Suscripciones que no está en la lista, el bot pregunta cada cuánto se paga: Mensual · Anual · 3 meses · 6 meses ·
otro número de meses · pago único. Desde ahí la reconoce sola (`20 usd claude`), calcula el próximo pago y avisa
en el resumen diario 3 días antes de cada renovación. El tope **anual** de Suscripciones se ajusta solo con la
lista; el **mensual** es el máximo que fijas tú (`/presupuesto suscripciones 500`) y se compara con el total por
mes (mensuales + anuales repartidas). `/suscripciones` las lista; `/suscripcion cancelar Netflix` la da de baja.

## Límite del día a día

`/limite 1500 rub` fija cuánto puedes gastar por día en el día a día (comida, salidas, transporte, gustos). La
semana vale 7 días y el mes, los días que tenga. No cuentan los gastos fijos del mes (`CATEGORIAS_FIJAS` en
`categorias.py`: vivienda, universidad, padres, servicios, suscripciones, salud…). Después de cada gasto, en
`/hoy`, `/semana`, `/mes` y en los resúmenes automáticos aparece cuánto llevas hoy, en la semana y en el mes,
con 🟢 / 🟡 (80%) / 🔴 (te pasaste) y cuánto te queda por día. `/limite` muestra el estado; `/limite 0` lo quita.

## Reloj de trabajo

Para saber **cuánto te toma de verdad** una tarea que repites, y no pasarte de hora.

Escribes **`/reloj`** y salen los botones:

```
⏱ 15 min    ⏱ 30 min    ⏱ 45 min
⏱ 1 hora    ⏱ 2 horas   ⏱ 3 horas
⏱ 4 horas   ⏱ 6 horas   ⏱ 8 horas
✏️ Otro      ♾ Sin tope
📊 Mis tiempos
```

Tocas una duración y eliges tu bloque: **Facebook, Freshtunes, Routenote, Criptomonedas,
Páginas web u Otros**. También puedes escribir una tarea libre. Las actividades se configuran
por perfil; estos seis bloques son los del perfil de José. Desde **📊 Mis tiempos** eliges primero la actividad y después la duración: por ejemplo,
**Facebook → 2 horas**. Al iniciar aparece el tiempo restante y el botón **⏱ Ver cronómetro**
permite consultarlo; cada 30 minutos llega un mensaje con el tiempo transcurrido y restante,
y al llegar al tope se avisa. El estado y los avisos sobreviven a los reinicios, sin repetir
los recordatorios atrasados. Cada bloque se inicia manualmente y conserva su promedio en
`/reloj tareas` o **📊 Historial y promedios** dentro de Mis tiempos. Mientras corre, `/reloj` te
muestra cuánto va con los botones de **Terminar** y **Cortar**.

Con **✏️ Otro** pones cualquier tiempo, escrito como te salga: `90`, `2 horas`, `1h30`, `1.5 h`.
El tope máximo es un día; más que eso se toma como un error de tecleo y te lo vuelve a pedir.

Si prefieres escribirlo de una vez, también vale:

```
/reloj facebook 45     arranca y avisa a los 45 min
/reloj fin             cierra el bloque y lo guarda
/reloj tareas          el promedio de cada tarea
```

La alarma llega como un **mensaje de Telegram**, igual que los resúmenes. Es una notificación, no
un despertador: si el chat está silenciado o el teléfono en *No molestar*, no suena. Si sigues, avisa **una segunda vez** a la mitad
pasado el tope (a los 67) y después se calla, para no ser un martillo. Sin número no hay alarma:
es un cronómetro suelto.

Al cerrar el bloque dice cuánto tomó y, desde la segunda vez, el **promedio, el mejor y el peor**.
Eso es lo que convierte el cronómetro en algo útil: a la tercera publicación ya sabes si media hora
es lo normal o si ese día te colgaste.

Los nombres no distinguen mayúsculas ni espacios: `Facebook`, `facebook` y `  FACEBOOK ` son la
misma tarea. Todo se guarda en `data/reloj.json`, en el servidor; no va a Notion.

**No hay ningún temporizador nuevo**: el bot ya está despierto esperando mensajes de Telegram, y
usa ese rato muerto para mandar las alarmas. Por eso pueden llegar con hasta medio minuto de
atraso, que en bloques de media hora no se nota. Y como el estado va a disco, un reinicio del bot
no se lleva el bloque que está corriendo.

## Excel con gráficos

`/excel` (o el botón 📊 Excel) manda por Telegram un Excel con los datos del momento y un gráfico en cada hoja:
Resumen (tienes vs debes, patrimonio neto, mes y año), Deudas, Cuentas, Metas, Presupuesto del mes, Por mes
(ingresos vs gastos y balance), Categorías (y necesidad vs deseo) y Movimientos del año. Todo en S/, $ y ₽.
Sirve en vez de los gráficos de Notion, que en el plan gratis permite uno solo.

## Gráficos en Notion

Abre la página **Finanzas** en Notion. Cada base tiene pestañas arriba con los gráficos:

| Base | Gráficos |
|---|---|
| **Movimientos** (desde 2026, lo que anotas por Telegram) | 📊 Gastos por categoría · 📈 Ingresos vs gastos por mes · 🍩 Necesidad vs deseo |
| **Historial 2025** (lo importado de la hoja de Google) | los mismos tres y 💳 Gastos por medio de pago |
| **Resúmenes** | 📈 Balance mensual · 🏦 Patrimonio neto |
| **Deudas** | 📉 Saldo por deuda |

En **Deudas** puedes completar a mano la tasa anual, la cuota y el día de pago; el bot los usa en
`/deudas` y en `/consejos` (te dice qué deuda pagar primero, la de mayor tasa).

## El mismo sistema para otra persona (perfil, idioma y moneda)

El código es uno solo. Lo que cambia de una persona a otra está en el `.env`:

| Variable | Qué decide |
|---|---|
| `PERFIL` | `perfiles/<nombre>.py`: sus categorías, sus bancos, sus alias, qué botones ve |
| `IDIOMA` | `idiomas/<código>.py`: cómo se llaman los botones y qué dicen los textos (`es`, `ru`) |
| `MONEDA_BASE` | En qué moneda se suma todo: `PEN`, `RUB`, `USD`, `EUR` |
| `ZONA_HORARIA` | El corte del día y la hora de los resúmenes |
| `SERVICIO` | El prefijo de los servicios de systemd y el usuario del sistema |

**La moneda base no es solo un símbolo.** De ella salen el tipo de cambio (`finanzas.tipo_de_cambio`
devuelve *unidades de la moneda base* por unidad de otra), cómo se escribe cada monto (`F.s`), qué dos
monedas lo acompañan (`MONEDAS_RESUMEN` del perfil) y el nombre de las columnas de Notion
(`config.columna`). Se define **una vez, antes de correr `setup_notion.py`**, y no se toca más:
cambiarla después crea columnas nuevas y deja las viejas con los datos dentro.

**Los textos.** El bot traduce buscando la frase en español: `t("¿Qué fecha?")`. Una frase sin
traducir sale en español en vez de romper el bot, así que se puede traducir de a poco — pero
entonces el que se entera de lo que falta es quien usa el bot. Por eso `tests/test_idiomas.py` lee
todos los `t("...")` del repo y, si a un idioma le falta alguno, **lo nombra entero**.

**Notion también.** Las bases, las columnas y los valores que son llaves del sistema (Gasto,
Activo, Débito…) se crean en el idioma del `.env`. El código sigue nombrándolos en español
(`f.get("Monto")`): la traducción pasa **solo en la frontera**, dentro de `notion.py`. Lo que es
dato de la persona —las categorías, los bancos, las metas— no se traduce nunca: ya viene del
perfil en su idioma.

**Los comandos** también salen del idioma (`COMANDOS`), pero en letras latinas: Telegram no
acepta cirílico en los comandos. Los nombres en español siguen funcionando siempre, así que un
mensaje viejo no se rompe.

Para agregar un idioma: copiar `idiomas/es.py`, traducir, y correr los tests.
Para agregar una persona: copiar un `perfiles/*.py`, cambiar los datos, y correr los tests.

## Puesta en marcha

1. **Bot nuevo de Telegram.** En **@BotFather**: `/newbot`, nombre "Mis Finanzas", usuario terminado en
   `bot` (por ejemplo `ian_finanzas_bot`). Te da el **token**.
2. **Página en Notion.** Ya está creada la página **Finanzas** en tu Notion (ID `3eb735083904812eaf30c99688fe32c3`, ya puesto en `.env.example`). Ábrela, menú `···` →
   **Conexiones** → conecta **la misma integración que usa Core Forever**. Sin ese paso la integración no
   ve la página y `setup_notion.py` no puede crear las bases.
3. **En el servidor** (el de Core Forever):
   ```bash
   ssh root@TU-SERVIDOR
   git clone https://github.com/ianmusicall-max/finanzas /opt/finanzas
   bash /opt/finanzas/deploy/instalar.sh        # la primera vez crea el .env y se detiene
   nano /opt/finanzas/.env                      # pega los tokens (ver abajo)
   bash /opt/finanzas/deploy/instalar.sh        # ahora sí: crea las bases, prende el bot y los resúmenes
   ```
   En el `.env`: `TELEGRAM_TOKEN` (el del bot nuevo), `NOTION_TOKEN` (cópialo de `/opt/core-forever/.env`),
   `NOTION_PARENT_PAGE_ID` (ya viene puesto). **Nunca pegues tokens en un chat ni los subas a git.**
4. **Tu ID de Telegram.** Escríbele cualquier cosa al bot: te responde tu ID. Pégalo en
   `TELEGRAM_USUARIOS` del `.env` y `systemctl restart finanzas-bot`.
5. **Tu historia de 2025** (opcional). Descarga la hoja "Copia de Finanzas Personales 2025" como .xlsx
   (Archivo → Descargar → Microsoft Excel), súbela al servidor y:
   ```bash
   cd /opt/finanzas
   sudo -u finanzas .venv/bin/python importar_hoja.py Finanzas.xlsx --probar   # muestra qué subiría
   sudo -u finanzas .venv/bin/python importar_hoja.py Finanzas.xlsx            # sube (unos 3 min)
   sudo -u finanzas .venv/bin/python resumen.py mensual --fecha 2025-03-01 --sin-telegram   # rellena resúmenes pasados
   ```
   Sube las pestañas Gastos, Ingresos y Ahorro (las metas). No duplica si lo corres dos veces. Las demás
   pestañas no se leen.

## Resúmenes automáticos

| Cuándo | Qué |
|---|---|
| Todos los días 21:30 | lo que anotaste hoy, cuánto llevas del mes contra el presupuesto, y alertas rojas si las hay |
| Domingo 20:00 | la semana (lunes a domingo): gastos vs. la semana anterior, en qué se fue, 50/30/20, patrimonio y consejos |
| Día 1, 08:00 | el mes que terminó, completo |

Para verlos o forzarlos a mano:
```bash
systemctl list-timers 'finanzas-*'
systemctl start finanzas-resumen@semanal
journalctl -u finanzas-bot -n 50
```

## Si el bot deja de contestar

**Se arregla solo.** Cada 5 minutos, `finanzas-vigia.timer` comprueba que el bot esté vivo; si está caído lo
levanta y te manda un Telegram:

- *⚠️ El bot se había apagado y lo levanté solo.* → ya podés seguir.
- *🔴 El bot se apagó y no pude levantarlo. Disco: …* → ahí sí hay que entrar al servidor; el mensaje te dice
  cuánto disco libre queda, que es la causa más común.

Como mucho un aviso por hora, para que no te inunde si el bot está reiniciándose en bucle.


Cada actualización reinicia el bot, y al reiniciar Telegram contesta **409** unos segundos (todavía da por
viva la consulta de la copia anterior). El bot ahora **lo espera** en vez de apagarse: hasta el 09/10/2026
salía con código 3 y `finanzas-bot.service` tiene prohibido reiniciar con ese código
(`RestartPreventExitStatus=2 3`), así que quedaba apagado y mudo hasta que alguien entrara al servidor.

Los scripts de actualización ahora comprueban que el bot quedó arriba y, si no, lo levantan de nuevo. Si
igual se queda callado:

```bash
ssh root@TU-SERVIDOR 'systemctl reset-failed finanzas-bot && systemctl restart finanzas-bot && systemctl is-active finanzas-bot'
```

Y para ver por qué se cayó:

```bash
ssh root@TU-SERVIDOR 'journalctl -u finanzas-bot --no-pager -n 30 -o cat'
```

## Actualizar

**Es automático.** El servidor revisa GitHub cada 5 minutos (`finanzas-autoupdate.timer`); si hay algo
nuevo lo baja, corre los tests y reinicia el bot. Si un test falla, vuelve a la versión anterior y el bot
sigue como estaba. Para ver qué hizo: `journalctl -u finanzas-autoupdate -n 20`.

Para forzarlo a mano:

```bash
ssh root@TU-SERVIDOR 'cd /opt/finanzas && git pull -q origin main && bash deploy/actualizar.sh'
```

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -t .
```

## Archivos

| Archivo | Qué hace |
|---|---|
| `bot.py` | el bot: lee Telegram, anota, responde comandos |
| `lector.py` | entiende "12.50 taxi yape ayer" |
| `categorias.py` | categorías, grupos 50/30/20, palabras clave, medios de pago |
| `finanzas.py` | sumas, presupuesto, patrimonio, metas y consejos |
| `informes.py` | textos de los resúmenes y la fila de Resúmenes |
| `resumen.py` | lo que corren los temporizadores |
| `reloj.py` | el cronómetro de `/reloj`: topes, alarmas y promedios por tarea |
| `notion.py` · `telegram.py` | clientes mínimos de las dos APIs |
| `setup_notion.py` | crea las bases (y les agrega columnas nuevas cuando las haya) |
| `importar_hoja.py` | sube la hoja de 2025 |

### Fechas de pago y avisos tres días antes

En Telegram escribe `/vencimiento Falabella 30` para una deuda existente o
`/vencimiento Luz 15` para un servicio. El último número es el día mensual
(de 1 a 31). Repite el comando para cambiarlo. Para bancos usa el nombre de
la deuda que aparece en `/deudas`; para servicios puedes elegir el nombre.
Consulta la lista y marca los pagos realizados en `/pagos`.

El aviso diario de las 9:00 (zona horaria configurada) recuerda los pagos
**tres días antes** y el día del vencimiento. También cubre los recordatorios
activos de tipo Pago o Deuda que ya estaban en Notion. Si el mes no tiene el
día indicado, vence el último día de ese mes. Requiere el timer de avisos
instalado; guardar la fecha no registra un gasto ni realiza un pago.

### 📋 Pendientes y Google Calendar

Entra al botón **📋 Pendientes** del menú o escribe `/pendientes`.
Pulsa **Agregar tareas** y escribe una o varias tareas, una por línea.
Después elige **Hoy**, **Mañana**, **En una semana**, **Otra fecha**
(DD/MM/AAAA) o **Sin fecha** para ir acumulando cosas por hacer.
Cada tarea tiene botones para cambiar su fecha límite o marcarla hecha.
La lista y los formularios se guardan por chat y sobreviven a reinicios.
Puedes salir de un formulario con **Cancelar** o cualquier comando.

**Google Calendar requiere autorización inicial.** Hasta conectarlo, las tareas
funcionan en Telegram y muestran «por sincronizar». Después, cada tarea con
fecha se guarda como evento de día completo en el calendario autorizado.
Los cambios hechos desde el bot se envían a Google; marcar una tarea hecha
pone ✅ en su evento. Quitar la fecha elimina ese evento del calendario.
Las tareas sin fecha se quedan en la lista. Los cambios hechos directamente
en Google Calendar no se importan al bot. Si Google falla, la tarea se conserva;
el botón **Sincronizar** vuelve a intentarlo sin duplicar eventos.

Configuración inicial (una vez, desde la Mac):

1. En [Google Cloud](https://console.cloud.google.com/), habilita **Google Calendar API**, configura el consentimiento OAuth y crea un cliente de tipo **Aplicación de escritorio**. Descarga el JSON y guárdalo fuera del repositorio.
2. Si la aplicación está en pruebas, agrega tu cuenta como usuario de prueba. Google puede hacer expirar la autorización a los siete días en modo de pruebas; para uso permanente revisa el estado de publicación de tu aplicación.
3. Obtén tu ID con `/id` en el bot y ejecuta `.venv/bin/python setup_google_calendar.py --cliente ~/Downloads/cliente.json --chat TU_ID`.
4. Abre el enlace que aparece en la Terminal en el navegador de esa Mac y autoriza Google Calendar.
5. Copia el archivo privado `data/google_calendar.json` a `/opt/finanzas/data/google_calendar.json` del servidor y dale propietario `finanzas:finanzas` y permisos `600` (usa la carpeta y usuario correspondientes si es otra instalación).
6. En Telegram, entra a **Pendientes → Sincronizar**. No hace falta reiniciar.

La autorización queda asociada al chat indicado; otro usuario del bot no
puede usar esa cuenta de Google. Los archivos privados de `data/` no se suben
a GitHub. No pegues el JSON, tokens ni contraseñas en el chat.
