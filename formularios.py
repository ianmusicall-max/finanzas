"""Los formularios del bot: las mismas preguntas que tenian los Google Forms
"Gastos 2025" e "Ingresos 2025", una por mensaje, con botones.

    Gasto:   fecha, medio de pago, credito o debito (solo si es tarjeta),
             categoria, moneda, descripcion, importe
    Ingreso: fecha, medio de pago, categoria, moneda, descripcion, importe
    Ahorro:  fecha, meta, medio de pago, moneda, importe
    Inversion: fecha, categoria, medio de pago, moneda, descripcion, importe

Al final muestra el resumen con Guardar, Corregir y Cancelar. Esta clase no
habla con Telegram ni con Notion: recibe lo que toco o escribio la persona y
devuelve que contestar. Guardar lo hace el bot.

Los botones llevan el paso en el callback ("f:medio:3"): un boton viejo de un
paso que ya paso no puede meter un dato en otra pregunta.
"""
import json
from datetime import date, timedelta
from typing import Optional

import categorias as C
from config import AJUSTES, DATA, MONEDA_BASE, hoy
from idiomas import BOTONES, t
from lector import FECHA, Movimiento, NoEntendi, _numero

# paso: (pregunta, tipo de respuesta)
PASOS = {
    "fecha": (t("📅 ¿Qué fecha?"), "fecha"),
    "medio": (t("🏦 ¿De qué cuenta sale?\n<i>El banco, la billetera o el efectivo con el que pagaste.</i>"), "opciones"),
    "medio_in": (t("🏦 ¿A qué cuenta entró el dinero?"), "opciones"),
    "frecuencia": (t("🗓 ¿Es un pago del mes o un pago anual?\n<i>Los anuales (por ejemplo iCloud o la VPN del año) "
                     "cuentan contra el presupuesto anual, no contra el del mes.</i>"), "opciones"),
    "tarjeta": (t("💳 ¿Crédito o débito?\n<i>Si es crédito, se suma a la deuda de esa tarjeta.</i>"), "opciones"),
    "cuotas": (t("🧾 ¿En cuántas cuotas?\n<i>Si lo pagas todo en el próximo estado de cuenta, "
                 "elige «Un solo pago».</i>"), "opciones"),
    "categoria": (t("🏷 ¿Qué categoría?"), "opciones"),
    "meta": (t("🎯 ¿Para qué meta es?"), "opciones"),
    "moneda": (t("💱 ¿En qué moneda?"), "opciones"),
    "descripcion": (t("📝 Escribe una descripción corta (por ejemplo: <i>almuerzo con Ana</i>)."), "texto"),
    "importe": (t("💰 ¿Cuánto fue? Escribe solo el número (por ejemplo: <code>45.50</code>)."), "numero"),
}

FORMULARIOS = {
    "gasto": ("Gasto", ["fecha", "medio", "tarjeta", "cuotas", "categoria", "frecuencia", "moneda", "descripcion", "importe"]),
    "ingreso": ("Ingreso", ["fecha", "medio_in", "categoria", "moneda", "descripcion", "importe"]),
    "ahorro": ("Ahorro", ["fecha", "meta", "medio", "moneda", "importe"]),
    "inversion": ("Inversión", ["fecha", "categoria", "medio", "moneda", "descripcion", "importe"]),
}
TITULOS = {"gasto": t("➖ Nuevo gasto"), "ingreso": t("➕ Nuevo ingreso"), "ahorro": t("🐷 Nuevo ahorro"),
           "inversion": t("📈 Nueva inversión")}
TIPOS_TARJETA = ["Débito", "Crédito"]
UN_PAGO = "Un solo pago"
CUOTAS = [UN_PAGO, "3", "6", "9", "12", "18", "24", "36"]
ETIQUETAS = {"fecha": t("Fecha"), "medio": t("Medio de pago"), "medio_in": t("Medio de pago"),
             "tarjeta": t("Tarjeta"), "cuotas": t("Cuotas"), "frecuencia": t("Pago"),
             "categoria": t("Categoría"), "meta": t("Meta"), "moneda": t("Moneda"),
             "descripcion": t("Descripción"), "importe": t("Importe")}
SIN_META = "Sin meta (ahorro general)"
CANCELAR = [(t("✖️ Cancelar"), "f:no")]


def _etiqueta(paso: str, tipo: str, o: str) -> str:
    """Lo que se LEE en el boton. El valor de `o` no cambia: es el que se compara y el que va a
    Notion, asi que traducirlo partiria los datos en dos idiomas. Los nombres propios (un medio
    de pago, una meta, una categoria) salen del perfil y ya estan en su idioma; `t()` los
    devuelve tal cual porque no estan en el diccionario."""
    if paso == "categoria":
        return "%s %s" % (C.emoji(tipo, o), o)
    if paso == "tarjeta":
        return ("💳 " if o == "Débito" else "🧾 ") + t(o)
    if paso == "cuotas":
        return t(UN_PAGO) if o == UN_PAGO else t("%s cuotas") % o
    return t(o)


# ---------------------------------------------------------------- recuerdos
# Lo ultimo que elegiste en cada pregunta sale primero la proxima vez.

def _recuerdos() -> dict:
    try:
        return json.loads(AJUSTES.read_text()).get("ultimos", {})
    except (OSError, ValueError, AttributeError):
        return {}


def _recordar(clave: str, valor: str) -> None:
    try:
        a = json.loads(AJUSTES.read_text())
    except (OSError, ValueError):
        a = {}
    a.setdefault("ultimos", {})[clave] = valor
    DATA.mkdir(parents=True, exist_ok=True)
    AJUSTES.write_text(json.dumps(a, indent=2, ensure_ascii=False))


# ---------------------------------------------------------------- formularios a medio llenar
# El servidor se reinicia el bot cada vez que baja cambios de GitHub. Si el formulario viviera
# solo en memoria, el que estuviera a medio llenar se perderia: al tocar el siguiente boton el bot
# le quita los botones al mensaje y contesta que ya termino, asi que la pregunta queda en pantalla
# sin opciones y parece trabada. Por eso se guarda en disco y se retoma donde iba.

ESTADOS = DATA / "formularios.json"


def _guardar_estados(estado: dict) -> None:
    filas = {}
    for chat, e in estado.items():
        d = dict(e["datos"])
        if isinstance(d.get("fecha"), date):
            d["fecha"] = d["fecha"].isoformat()
        filas[str(chat)] = {"forma": e["forma"], "i": e["i"], "datos": d,
                            "corrigiendo": e["corrigiendo"], "dia": hoy().isoformat()}
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        ESTADOS.write_text(json.dumps(filas, ensure_ascii=False))
    except OSError:
        pass   # si no se puede escribir, el bot sigue andando con lo que tiene en memoria


def _cargar_estados() -> dict:
    """Lo que habia a medio llenar cuando el bot se apago. Lo de otro dia se descarta."""
    try:
        filas = json.loads(ESTADOS.read_text())
    except (OSError, ValueError, AttributeError):
        return {}
    out = {}
    for chat, e in (filas.items() if isinstance(filas, dict) else []):
        try:
            if e.get("dia") != hoy().isoformat() or e.get("forma") not in FORMULARIOS:
                continue
            d = dict(e.get("datos") or {})
            if d.get("fecha"):
                d["fecha"] = date.fromisoformat(d["fecha"])
            out[int(chat)] = {"forma": e["forma"], "i": int(e["i"]), "datos": d,
                              "corrigiendo": bool(e.get("corrigiendo"))}
        except (AttributeError, KeyError, TypeError, ValueError):
            continue   # una fila rota no puede dejar al bot sin arrancar
    return out


def _fecha_texto(d: date) -> str:
    if d == hoy():
        return t("hoy (%s)") % d.strftime("%d/%m")
    if d == hoy() - timedelta(days=1):
        return t("ayer (%s)") % d.strftime("%d/%m")
    return d.strftime("%d/%m/%Y")


def _botones(pares: list, por_fila: int = 2) -> list:
    return [pares[i:i + por_fila] for i in range(0, len(pares), por_fila)]


class Formularios:
    def __init__(self, metas=None, anuales=None):
        """metas: funcion que devuelve los nombres de las metas de Notion (para el formulario de ahorro).
        anuales: funcion que devuelve las categorias con presupuesto anual (preguntan mensual o anual)."""
        self.estado = _cargar_estados()   # chat -> {"forma", "i", "datos", "corrigiendo"}
        self.metas = metas or (lambda: [])
        self.anuales = anuales or (lambda: set())

    def activo(self, chat) -> bool:
        return chat in self.estado

    def _guardar(self) -> None:
        _guardar_estados(self.estado)

    def cancelar(self, chat) -> list:
        self.estado.pop(chat, None)
        self._guardar()
        return [{"texto": t("Cancelado. No se guardó nada.")}]

    # ---------------------------------------------------------------- inicio
    def iniciar(self, chat, forma: str) -> list:
        self.estado[chat] = {"forma": forma, "i": 0, "datos": {}, "corrigiendo": False}
        r = [{"texto": "<b>%s</b>" % TITULOS[forma]}] + self._preguntar(chat)
        self._guardar()
        return r

    def _aplica(self, chat, paso: str) -> bool:
        """Crédito o débito solo se pregunta si se pagó con un banco o tarjeta."""
        if paso == "tarjeta":
            return self.estado[chat]["datos"].get("medio") in C.TARJETAS
        if paso == "cuotas":
            # solo tiene sentido si se pago a credito con una tarjeta
            d = self.estado[chat]["datos"]
            return d.get("medio") in C.TARJETAS and d.get("tarjeta") == "Crédito"
        if paso == "frecuencia":
            # en Suscripciones la frecuencia la da la lista de suscripciones (el bot pregunta si es nueva)
            cat = self.estado[chat]["datos"].get("categoria")
            return cat in self.anuales() and cat != "Suscripciones"
        return True

    def _pasos(self, chat) -> list:
        return [p for p in FORMULARIOS[self.estado[chat]["forma"]][1] if self._aplica(chat, p)]

    def _paso(self, chat) -> Optional[str]:
        e = self.estado[chat]
        pasos = FORMULARIOS[e["forma"]][1]
        while e["i"] < len(pasos) and not self._aplica(chat, pasos[e["i"]]):
            e["i"] += 1
        return pasos[e["i"]] if e["i"] < len(pasos) else None

    def opciones(self, chat, paso: str) -> list:
        forma = self.estado[chat]["forma"]
        tipo = FORMULARIOS[forma][0]
        if paso in ("medio", "medio_in"):
            lista = list(C.MEDIOS)
        elif paso == "categoria":
            lista = C.nombres(tipo)
        elif paso == "moneda":
            lista = list(C.MONEDAS)
        elif paso == "tarjeta":
            lista = list(TIPOS_TARJETA)
        elif paso == "cuotas":
            return list(CUOTAS)   # sin recordar la ultima: cada compra se pacta aparte
        elif paso == "frecuencia":
            lista = ["Mensual", "Anual"]
        elif paso == "meta":
            lista = list(self.metas()) + [SIN_META]
        else:
            return []
        ultimo = _recuerdos().get("%s.%s" % (forma, paso))
        if ultimo in lista:
            lista.remove(ultimo)
            lista.insert(0, ultimo)
        return lista

    def _botones_fecha(self, extra: Optional[tuple] = None) -> list:
        d = hoy()
        filas = [[(t("Hoy %s") % d.strftime("%d/%m"), "f:fecha:0"), (t("Ayer"), "f:fecha:1"),
                 (t("Anteayer"), "f:fecha:2")]]
        if extra:
            filas.append([extra])
        filas.append(CANCELAR)
        return filas

    def _preguntar(self, chat) -> list:
        paso = self._paso(chat)
        if paso is None:
            return self._resumen(chat)
        pregunta, clase = PASOS[paso]
        if clase == "opciones":
            lista = self.opciones(chat, paso)
            tipo = FORMULARIOS[self.estado[chat]["forma"]][0]
            pares = [(_etiqueta(paso, tipo, o), "f:%s:%d" % (paso, k)) for k, o in enumerate(lista)]
            por_fila = 4 if paso in ("moneda", "cuotas") else 3 if paso in ("medio", "medio_in") else 2
            return [{"texto": pregunta, "botones": _botones(pares, por_fila) + [CANCELAR]}]
        if clase == "fecha":
            return [{"texto": pregunta + t("\n<i>O escribe la fecha: 15/09</i>"),
                     "botones": self._botones_fecha((t("📅 Otra fecha"), "f:fecha:otra"))}]
        if clase == "texto":
            return [{"texto": pregunta, "botones": [[(t("Omitir"), "f:descripcion:-")], CANCELAR]}]
        return [{"texto": pregunta, "botones": [CANCELAR]}]

    # ---------------------------------------------------------------- respuestas
    def boton(self, chat, data: str) -> list:
        """data viene sin el prefijo "f:". Guarda el estado salga por donde salga."""
        if chat not in self.estado:
            return [self.reempezar()]
        r = self._boton(chat, data)
        self._guardar()
        return r

    def texto(self, chat, texto: str) -> list:
        r = self._texto(chat, texto)
        self._guardar()
        return r

    def _boton(self, chat, data: str) -> list:
        if data == "no":
            return self.cancelar(chat)
        if data == "fix":
            return self._menu_corregir(chat)
        if data.startswith("edit:"):
            e = self.estado[chat]
            pasos = FORMULARIOS[e["forma"]][1]
            campo = data[5:]
            if campo in pasos:
                e["i"] = pasos.index(campo)
                e["corrigiendo"] = True
                return self._preguntar(chat)
            return self._resumen(chat)
        paso, _, valor = data.partition(":")
        if paso != self._paso(chat):
            return [{"texto": t("Ese botón era de una pregunta anterior.")}] + self._preguntar(chat)
        e = self.estado[chat]
        if paso == "fecha":
            if valor == "otra":
                return [{"texto": t("Escribe la fecha, por ejemplo <code>15/09</code> o <code>15/09/2025</code>."),
                         "botones": self._botones_fecha()}]
            e["datos"]["fecha"] = hoy() - timedelta(days=int(valor))
        elif paso == "descripcion" and valor == "-":
            e["datos"]["descripcion"] = ""
        else:
            lista = self.opciones(chat, paso)
            try:
                elegido = lista[int(valor)]
            except (ValueError, IndexError):
                return self._preguntar(chat)
            e["datos"][paso] = elegido
            _recordar("%s.%s" % (e["forma"], paso), elegido)
        return self._avanzar(chat)

    def _texto(self, chat, texto: str) -> list:
        paso = self._paso(chat)
        e = self.estado[chat]
        if paso is None:
            return [{"texto": t("Toca Guardar, Corregir o Cancelar.")}] + self._resumen(chat)
        clase = PASOS[paso][1]
        escrito = texto.strip()
        if clase == "fecha":
            m = FECHA.search(escrito)
            if not m:
                return [{"texto": t("No entendí la fecha. Escríbela así: <code>15/09</code> o toca un botón.")}]
            d, mes = int(m.group(1)), int(m.group(2))
            anio = int(m.group(3)) if m.group(3) else hoy().year
            anio += 2000 if anio < 100 else 0
            try:
                f = date(anio, mes, d)
            except ValueError:
                return [{"texto": t("Esa fecha no existe. Prueba otra vez.")}]
            if not m.group(3) and f > hoy():
                f = date(anio - 1, mes, d)
            e["datos"]["fecha"] = f
        elif clase == "numero":
            try:
                n = _numero(escrito.replace(" ", "").lstrip("S/$€₽").strip())
            except ValueError:
                return [{"texto": t("Escribe solo el número, por ejemplo <code>45.50</code>.")}]
            if n <= 0:
                return [{"texto": t("El importe tiene que ser mayor que cero.")}]
            e["datos"]["importe"] = round(n, 2)
        elif clase == "texto":
            e["datos"]["descripcion"] = escrito[:200]
        else:
            # pregunta de botones: se acepta escribir la opcion
            lista = self.opciones(chat, paso)
            hit = next((o for o in lista if C.normal(o) == C.normal(escrito)), None) or \
                next((o for o in lista if C.normal(escrito) and C.normal(escrito) in C.normal(o)), None)
            if not hit:
                return [{"texto": t("Elige una de las opciones con los botones.")}] + self._preguntar(chat)
            e["datos"][paso] = hit
        return self._avanzar(chat)

    def _avanzar(self, chat) -> list:
        e = self.estado[chat]
        pasos = FORMULARIOS[e["forma"]][1]
        if e["corrigiendo"] and pasos[e["i"]] == "medio" and "tarjeta" in pasos and self._aplica(chat, "tarjeta"):
            e["i"] = pasos.index("tarjeta")   # cambio a un banco: falta saber si es credito o debito
        elif e["corrigiendo"] and pasos[e["i"]] == "categoria" and "frecuencia" in pasos and self._aplica(chat, "frecuencia"):
            e["i"] = pasos.index("frecuencia")   # categoria con pagos anuales: falta saber cual es
        elif e["corrigiendo"]:
            e["corrigiendo"] = False
            e["i"] = len(pasos)
        else:
            e["i"] += 1
        return self._preguntar(chat)

    # ---------------------------------------------------------------- final
    def _resumen(self, chat) -> list:
        e = self.estado[chat]
        d = e["datos"]
        tipo = FORMULARIOS[e["forma"]][0]
        l = [t("<b>%s</b> · revisa antes de guardar") % TITULOS[e["forma"]], ""]
        for paso in self._pasos(chat):
            v = d.get(paso)
            if paso == "fecha":
                v = _fecha_texto(v)
            elif paso == "importe":
                v = "%s %s" % (d.get("moneda", ""), "{:,.2f}".format(v))
            elif paso == "categoria":
                v = "%s %s" % (C.emoji(tipo, v), v)
            elif paso == "descripcion" and not v:
                v = "—"
            l.append("%s: <b>%s</b>" % (ETIQUETAS[paso], v))
        return [{"texto": "\n".join(l),
                 "botones": [[(t("✅ Guardar"), "f:ok"), (t("✏️ Corregir"), "f:fix")], CANCELAR]}]

    def _menu_corregir(self, chat) -> list:
        e = self.estado[chat]
        pares = [(ETIQUETAS[p], "f:edit:" + p) for p in self._pasos(chat)]
        return [{"texto": t("¿Qué quieres corregir?"), "botones": _botones(pares, 3)}]

    def reempezar(self) -> dict:
        """Cuando ya no queda nada de ese formulario: en vez de dejar la pregunta muda, botones
        para arrancar de nuevo (los "m:" los entiende el bot, como los del menu)."""
        return {"texto": t("Ese formulario ya no está (me reinicié). Empezamos de nuevo:"),
                "botones": [[(BOTONES["gasto"], "m:gasto"), (BOTONES["ingreso"], "m:ingreso")],
                            [(BOTONES["ahorro"], "m:ahorro"), (BOTONES["inversion"], "m:inversion")]]}

    def terminar(self, chat):
        """Saca el movimiento listo para guardar y cierra el formulario.
        Devuelve (Movimiento, nombre de la meta o None)."""
        e = self.estado.pop(chat)
        self._guardar()
        d = e["datos"]
        tipo = FORMULARIOS[e["forma"]][0]
        meta = d.get("meta")
        if e["forma"] == "ahorro":
            if not meta or meta == SIN_META:
                meta = None
            categoria = C.ahorro_de_meta(meta)
            descripcion = t("Ahorro para %s") % meta if meta else t("Ahorro")
        else:
            categoria = d["categoria"]
            descripcion = d.get("descripcion") or categoria
        mov = Movimiento(tipo=tipo, monto=d["importe"], moneda=d.get("moneda") or MONEDA_BASE,
                         descripcion=descripcion[:1].upper() + descripcion[1:], categoria=categoria,
                         medio=d.get("medio") or d.get("medio_in"), fecha=d.get("fecha") or hoy(),
                         cuenta="Gastos" if tipo == "Gasto" else None,
                         tarjeta=d.get("tarjeta") if d.get("medio") in C.TARJETAS and tipo == "Gasto" else None,
                         frecuencia="Anual" if d.get("frecuencia") == "Anual" and categoria in self.anuales()
                         and categoria != "Suscripciones" else None,
                         cuotas=int(d["cuotas"]) if (d.get("cuotas") or UN_PAGO) != UN_PAGO
                         and d.get("tarjeta") == "Crédito" and tipo == "Gasto" else None)
        return mov, meta

    def listo(self, chat) -> bool:
        return chat in self.estado and self._paso(chat) is None
