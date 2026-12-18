import json
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import categorias as C  # noqa: E402
import finanzas as F  # noqa: E402
import formularios  # noqa: E402
import reloj  # noqa: E402
import pendientes  # noqa: E402
from bot import Bot, codigo_salida, leer_patrimonio  # noqa: E402
from lector import Movimiento  # noqa: E402
from telegram import TelegramError  # noqa: E402
from tests.fakes import BASES, FakeNotion, FakeTelegram  # noqa: E402

YO = 7


def mensaje(texto, user=YO, chat=YO, tipo="private"):
    return {"update_id": 1, "message": {"chat": {"id": chat, "type": tipo}, "from": {"id": user}, "text": texto}}


def boton(data, user=YO, chat=YO):
    return {"update_id": 2, "callback_query": {"id": "cb", "from": {"id": user}, "data": data,
                                               "message": {"chat": {"id": chat, "type": "private"}, "message_id": 9}}}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        # cada test con sus propios archivos: ni el tipo de cambio, ni lo ultimo elegido en los
        # formularios, ni el formulario a medio llenar se pasan de un test al siguiente
        self._guardados = (F.AJUSTES, formularios.AJUSTES, formularios.DATA, formularios.ESTADOS,
                           reloj.DATA, reloj.ESTADO, pendientes.ESTADO, pendientes.GOOGLE)
        F.AJUSTES = formularios.AJUSTES = tmp / "ajustes.json"
        formularios.DATA = tmp
        formularios.ESTADOS = tmp / "formularios.json"
        pendientes.ESTADO = tmp / "pendientes.json"
        pendientes.GOOGLE = tmp / "google_calendar.json"
        reloj.DATA = tmp                      # el bot le pregunta por cada mensaje de texto
        reloj.ESTADO = tmp / "reloj.json"
        self.tg, self.n = FakeTelegram(), FakeNotion()
        self.bot = Bot(self.tg, self.n, BASES, {YO})

    def tearDown(self):
        (F.AJUSTES, formularios.AJUSTES, formularios.DATA, formularios.ESTADOS,
         reloj.DATA, reloj.ESTADO, pendientes.ESTADO, pendientes.GOOGLE) = self._guardados
        self._tmp.cleanup()

    def di(self, texto):
        self.bot.procesar(mensaje(texto))
        return self.tg.ultimo

    def toca(self, etiqueta):
        self.bot.procesar(boton(self.tg.data_de(etiqueta)))
        return self.tg.ultimo

    @property
    def movs(self):
        return self.n.dbs["db-mov"]


class Autorizacion(Base):
    def test_sin_usuarios_dice_el_id(self):
        b = Bot(self.tg, self.n, BASES, set())
        b.procesar(mensaje("45 almuerzo", user=555, chat=555))
        self.assertIn("555", self.tg.ultimo)
        self.assertEqual(self.movs, [])

    def test_extrano_una_sola_vez(self):
        self.bot.procesar(mensaje("hola", user=9, chat=9))
        self.bot.procesar(mensaje("hola", user=9, chat=9))
        self.assertEqual(len(self.tg.enviados), 1)

    def test_grupos_se_ignoran(self):
        self.bot.procesar(mensaje("45 almuerzo", tipo="group"))
        self.assertEqual(self.tg.enviados, [])


class Anotar(Base):
    def test_gasto_queda_en_notion(self):
        t = self.di("45 almuerzo interbank")
        self.assertIn("Restaurantes y cafés", t)
        self.assertIn("S/ 45.00", t)
        f = self.movs[0]
        self.assertEqual((f["Tipo"], f["Monto S/"], f["Medio de pago"], f["Grupo"], f["Origen"]),
                         ("Gasto", 45, "Interbank", "Deseo", "Telegram"))

    def test_categoria_desconocida_pregunta(self):
        self.di("80 cosas raras")
        self.toca("Movilidad")
        self.assertEqual(self.movs[0]["Categoría"], "Movilidad")
        self.assertEqual(self.movs[0]["Grupo"], "Necesidad")

    def test_cambiar_categoria(self):
        self.di("30 uber")
        self.toca("Cambiar categoría")
        self.toca("Viajes")
        self.assertEqual(self.movs[0]["Categoría"], "Viajes")

    def test_deshacer_con_boton_y_comando(self):
        self.di("30 uber")
        self.toca("Deshacer")
        self.assertEqual(self.movs, [])
        self.di("20 taxi")
        self.di("/deshacer")
        self.assertEqual(self.movs, [])
        self.assertIn("No hay nada", self.di("/deshacer"))

    def test_no_entendi(self):
        self.assertIn("No encontré el monto", self.di("almuerzo"))
        self.assertEqual(self.movs, [])

    def test_comando_forzado(self):
        self.di("/ingreso 200 regalo")
        self.assertEqual(self.movs[0]["Tipo"], "Ingreso")

    def test_dolares_muestra_conversion(self):
        self.di("/tc 3.70")
        self.di("+100 usd facebook")
        t = self.tg.enviados[-2][1]
        self.assertIn("USD 100.00 = S/ 370.00", t)


class AhorroYMetas(Base):
    def test_ahorro_suma_a_la_meta_y_se_deshace(self):
        self.di("/meta Fondo de emergencia 20000")
        t = self.di("ahorro 500 emergencia")
        self.assertIn("S/ 500.00 de S/ 20,000.00", t)
        self.assertEqual(self.n.dbs["db-met"][0]["Ahorrado S/"], 500)
        self.toca("Deshacer")
        self.assertEqual(self.n.dbs["db-met"][0]["Ahorrado S/"], 0)

    def test_metas_lista(self):
        self.di("/meta Auto 100k")
        self.assertIn("S/ 100,000.00", self.di("/metas"))


class Presupuesto(Base):
    def test_fijar_y_avisar(self):
        self.assertIn("S/ 100.00 · $ 26.67 · ₽ 2,222 al mes", self.di("/presupuesto comida 100"))
        self.assertIn("🟡", self.di("85 almuerzo"))
        self.assertIn("Pasaste el presupuesto", self.di("20 cafe"))
        t = self.di("/presupuesto")
        self.assertIn("🔴 Restaurantes y cafés", t)

    def test_categoria_invalida(self):
        self.assertIn("No reconozco", self.di("/presupuesto zzz 100"))


class Patrimonio(Base):
    def test_activos_y_deudas(self):
        self.di("/activo Interbank 5200")
        self.di("/deuda Tarjeta Ripley 1200")
        t = self.di("/activo Interbank 6000")
        self.assertIn("antes S/ 5,200.00", t)
        self.assertIn("Patrimonio neto: <b>S/ 4,800.00 · $ 1,280.00 · ₽ 106,667</b>", t)
        self.assertIn("Lo que debes", self.di("/patrimonio"))

    def test_leer_patrimonio(self):
        self.assertEqual(leer_patrimonio("Activo", "Binance 800 usd"), ("Binance", 800, "USD", "Cripto"))
        self.assertEqual(leer_patrimonio("Activo", "Auto 45000"), ("Auto", 45000, "PEN", "Vehículo"))
        self.assertEqual(leer_patrimonio("Pasivo", "Tarjeta Ripley 1,200"), ("Tarjeta Ripley", 1200, "PEN", "Tarjeta de crédito"))


class Deudas(Base):
    @property
    def deudas(self):
        return self.n.dbs["db-deu"]

    def test_deuda_va_a_la_base_deudas(self):
        t = self.di("/deuda Tarjeta Ripley 1200")
        self.assertIn("Total de deudas: <b>S/ 1,200.00 · $ 320.00 · ₽ 26,667</b>", t)
        d = self.deudas[0]
        self.assertEqual((d["Deuda"], d["Tipo"], d["Saldo"], d["Monto original"], d["Estado"]),
                         ("Tarjeta Ripley", "Tarjeta de crédito", 1200, 1200, "Activa"))
        self.assertEqual(self.n.dbs["db-pat"], [])
        t = self.di("/deuda Tarjeta Ripley 1500")
        self.assertIn("antes S/ 1,200.00", t)
        self.assertEqual(len(self.deudas), 1)

    def test_cuenta_en_el_patrimonio_neto(self):
        self.di("/activo Interbank 5200")
        self.di("/deuda Préstamo BCP 2000")
        t = self.di("/patrimonio")
        self.assertIn("Patrimonio neto: S/ 3,200.00", t)
        self.assertIn("Préstamo BCP", t)

    def test_pago_baja_el_saldo_hasta_pagarla(self):
        self.di("/deuda Tarjeta Ripley 1000")
        t = self.di("/pago ripley 300")
        self.assertIn("Te queda: <b>S/ 700.00 · $ ", t)
        self.assertEqual(self.deudas[0]["Saldo"], 700)
        self.assertEqual(self.movs, [])  # pagar una deuda no es un gasto nuevo
        t = self.di("/pago ripley 700")
        self.assertIn("pagada por completo", t)
        self.assertEqual(self.deudas[0]["Estado"], "Pagada")
        self.assertIn("No tienes deudas activas", self.di("/deudas"))

    def test_pago_en_otra_moneda(self):
        F.fijar_tipo_de_cambio("USD", 4.0)
        self.di("/deuda Juan 100 usd")
        self.assertEqual(self.deudas[0]["Tipo"], "Otra")
        self.di("/pago juan 200 soles")
        self.assertEqual(self.deudas[0]["Saldo"], 50)

    def test_lista_y_errores(self):
        self.di("/deuda Tarjeta Ripley 1200")
        self.di("/deuda Préstamo BCP 15000")
        self.n.dbs["db-deu"][1].update({"Tasa anual": 0.18, "Cuota mensual": 800, "Día de pago": 5})
        t = self.di("/deudas")
        self.assertIn("Deudas: S/ 16,200.00", t)
        self.assertLess(t.index("Préstamo BCP"), t.index("Tarjeta Ripley"))
        self.assertIn("tasa 18%", t)
        self.assertIn("Cuotas al mes: S/ 800.00", t)
        self.assertIn("No encuentro", self.di("/pago visa 10"))
        self.assertIn("¿A qué deuda le pagaste?", self.di("/pago"))
        self.assertIn("Pagar Préstamo BCP", [t for t, _ in self.tg.botones()][0])
        self.assertIn("Escribe el nombre", self.di("/deuda"))

    def test_avalancha_en_consejos(self):
        self.di("/deuda Tarjeta Ripley 1200")
        self.di("/deuda Préstamo BCP 15000")
        self.n.dbs["db-deu"][0]["Tasa anual"] = 0.65
        self.n.dbs["db-deu"][1]["Tasa anual"] = 0.18
        self.di("+3000 sueldo")
        self.assertIn("avalancha: paga el mínimo en todas y lo extra a Tarjeta Ripley", self.di("/consejos"))

    def test_sin_base_deudas_sigue_en_patrimonio(self):
        bases = {k: v for k, v in self.bot.bases.items() if k != "Deudas"}
        b = Bot(self.tg, self.n, bases, {YO})
        b.procesar(mensaje("/deuda Tarjeta Ripley 1200"))
        self.assertEqual(self.n.dbs["db-pat"][0]["Clase"], "Pasivo")

    def test_editar_en_notion(self):
        F.fijar_tipo_de_cambio("RUB", 0.05)
        self.di("/deuda Tarjeta Falabella 1000")
        self.di("/deuda Luis 2000 rub")
        fal, luis = self.n.dbs["db-deu"]
        fal["Saldo"] = 400                       # lo cambio a mano en Notion, sin tocar Saldo S/
        luis["Saldo"] = 0
        self.n.dbs["db-deu"].append({"_id": "%032d" % 999, "_orden": 2, "Deuda": "Janet", "Saldo": 300})
        t = self.di("/deudas")
        self.assertIn("Deudas: S/ 700.00", t)    # 400 + 300 (Janet, sin moneda = soles)
        self.assertNotIn("Luis", t)
        self.assertEqual((fal["Saldo S/"], luis["Estado"]), (400, "Pagada"))
        self.assertEqual((self.n.dbs["db-deu"][2]["Saldo S/"], self.n.dbs["db-deu"][2]["Estado"]), (300, "Activa"))

    def test_tres_monedas(self):
        F.fijar_tipo_de_cambio("USD", 3.38)
        F.fijar_tipo_de_cambio("RUB", 0.0428)
        self.assertEqual(F.s3(1000), "S/ 1,000.00 · $ 295.86 · ₽ 23,364")
        self.assertEqual(F.s3(-20), "-S/ 20.00 · -$ 5.92 · -₽ 467")
        self.di("+100 usd facebook")
        t = self.tg.enviados[-2][1]
        self.assertIn("USD 100.00 = S/ 338.00 · $ 100.00 · ₽ 7,897", t)
        self.assertEqual((self.movs[0]["Monto USD"], self.movs[0]["Monto RUB"]), (100, 7897))
        self.di("/deuda Luis 2941")
        self.di("/deudas")
        d = self.n.dbs["db-deu"][0]
        self.assertEqual((d["Saldo USD"], d["Saldo RUB"]), (870.12, 68715))

    def test_comando_tc(self):
        self.assertIn("de respaldo", self.di("/tc"))
        self.assertIn("fijo desde ahora", self.di("/tc 3.38"))
        t = self.di("/tc")
        self.assertIn("1 dólar = S/ 3.38 · <i>fijado por ti</i>", t)
        self.di("/tc rub 0.0428")
        self.assertIn("1 dólar = ₽ 78.97", self.di("/tc"))
        t = self.di("/tc auto")
        self.assertIn("vuelve a ser automático", t)
        self.assertNotIn("fijado por ti", t)

    def test_cuenta_en_dolares_sigue_al_cambio(self):
        F.fijar_tipo_de_cambio("USD", 3.38)
        self.di("/activo Interbank dólares 1497 usd")
        F.fijar_tipo_de_cambio("USD", 3.50)
        self.assertIn("S/ 5,239.50", self.di("/patrimonio"))
        self.assertEqual(self.n.dbs["db-pat"][0]["Valor S/"], 5239.5)

    def test_menu_tiene_deudas(self):
        self.di("/start")
        self.assertIn("No tienes deudas activas", self.toca("Deudas"))


class Resumenes(Base):
    def test_hoy_semana_mes(self):
        self.di("+3000 sueldo")
        self.di("45 almuerzo")
        self.assertIn("S/ 45.00", self.di("/hoy"))
        self.assertIn("Gastos: <b>S/ 45.00 · $ 12.00 · ₽ 1,000</b>", self.di("/semana"))
        self.assertIn("tasa de ahorro 98%", self.di("/mes"))
        self.bot.procesar(boton("m:presupuesto"))
        self.assertIn("Presupuesto", self.tg.ultimo)

    def test_consejos_y_metodos(self):
        self.di("+1000 sueldo")
        self.di("1200 alquiler")
        self.assertIn("🔴", self.di("/consejos"))
        self.assertIn("50/30/20", self.di("/metodos"))

    def test_ultimos(self):
        self.di("45 almuerzo")
        self.di("12 taxi")
        t = self.di("/ultimos")
        self.assertLess(t.index("Taxi"), t.index("Almuerzo"))


class Salida(unittest.TestCase):
    def test_codigos(self):
        self.assertEqual(codigo_salida(TelegramError("x", 401)), 2)
        self.assertEqual(codigo_salida(TelegramError("x", 409)), 3)
        self.assertEqual(codigo_salida(TelegramError("x", 500)), 1)


class Reinicio(unittest.TestCase):
    """Al reiniciar, Telegram contesta 409 unos segundos porque todavia da por viva la consulta
    de la copia anterior. Si el bot se va con codigo 3, systemd NO lo vuelve a levantar
    (RestartPreventExitStatus=3) y queda apagado sin que nadie se entere: tiene que esperar."""

    def correr(self, respuestas, dormir=None):
        class TG(FakeTelegram):
            def updates(self, offset, timeout=30):
                r = respuestas.pop(0)
                if isinstance(r, Exception):
                    raise r
                return r
        bot = Bot(TG(), FakeNotion(), BASES, {YO})
        import bot as modulo
        viejo, modulo.time.sleep = modulo.time.sleep, (dormir if dormir is not None else lambda s: None)
        try:
            return bot.correr()
        finally:
            modulo.time.sleep = viejo

    def test_el_409_pasajero_se_espera_y_el_bot_sigue(self):
        esperas = []
        # tres 409 como los de un reinicio, despues la cola contesta bien, y al final un 401
        # (token malo) solo para que el bucle termine y el test pueda mirar el resultado
        salida = self.correr([TelegramError("conflict", 409)] * 3 + [[], [],
                                                                    TelegramError("x", 401)],
                             dormir=esperas.append)
        self.assertEqual(esperas, [10, 10, 10])      # esperó en vez de morirse
        self.assertEqual(salida, 2)                  # siguió leyendo la cola hasta el 401 final

    def test_un_409_que_no_se_va_si_termina_apagando(self):
        """Si despues de ~90 s sigue en 409, es otra copia de verdad: ahi si hay que avisar."""
        self.assertEqual(self.correr([TelegramError("conflict", 409)] * 10), 3)

    def test_un_409_entre_dos_buenos_no_gasta_los_intentos(self):
        esperas = []
        self.correr([TelegramError("conflict", 409), [],
                     TelegramError("conflict", 409), [], TelegramError("x", 401)],
                    dormir=esperas.append)
        self.assertEqual(esperas, [10, 10])          # el contador se reinicia al leer bien

    def test_el_401_no_se_reintenta(self):
        self.assertEqual(self.correr([TelegramError("unauthorized", 401)]), 2)


if __name__ == "__main__":
    unittest.main()


class Formularios(Base):
    def setUp(self):
        super().setUp()
        import formularios
        self._fa = formularios.AJUSTES
        formularios.AJUSTES = F.AJUSTES

    def tearDown(self):
        import formularios
        formularios.AJUSTES = self._fa
        super().tearDown()

    def test_gasto_completo_como_el_google_form(self):
        self.di("/gasto")
        self.assertIn("Nuevo gasto", self.tg.enviados[-2][1])
        self.assertIn("¿Qué fecha?", self.tg.ultimo)
        self.toca("Ayer")
        self.assertIn("¿De qué cuenta sale?", self.tg.ultimo)   # la primera pregunta de verdad es el banco
        self.toca("T-Bank")
        self.assertIn("¿Crédito o débito?", self.tg.ultimo)
        self.toca("Débito")
        self.toca("Medicina")
        self.toca("RUB")
        self.assertIn("descripción", self.tg.ultimo)
        self.di("pastillas para la gripe")
        self.assertIn("¿Cuánto fue?", self.tg.ultimo)
        self.assertIn("número", self.di("mucho"))
        t = self.di("1.250,50")
        self.assertIn("revisa antes de guardar", t)
        self.assertIn("RUB 1,250.50", t)
        self.assertEqual(self.movs, [])          # nada se guarda sin tocar Guardar
        self.toca("Guardar")
        f = self.movs[0]
        self.assertEqual((f["Tipo"], f["Cuenta"], f["Medio de pago"], f["Categoría"], f["Moneda"], f["Monto"], f["Descripción"]),
                         ("Gasto", "Gastos", "T-Bank", "Medicina", "RUB", 1250.5, "Pastillas para la gripe"))
        self.assertEqual(f["Fecha"], (F.hoy() - F.timedelta(days=1)).isoformat())
        self.assertAlmostEqual(f["Monto S/"], round(1250.5 * F.tipo_de_cambio("RUB"), 2))

    def test_corregir_antes_de_guardar(self):
        self.di("/gasto")
        for b in ("Hoy", "Interbank", "Débito", "Supermercado", "PEN"):
            self.toca(b)
        self.toca("Omitir")
        self.di("80")
        self.toca("Corregir")
        self.toca("Importe")
        t = self.di("85")
        self.assertIn("PEN 85.00", t)            # vuelve directo al resumen
        self.toca("Guardar")
        self.assertEqual((self.movs[0]["Monto"], self.movs[0]["Descripción"]), (85, "Supermercado"))

    def test_lo_ultimo_elegido_sale_primero(self):
        self.di("/gasto")
        self.toca("Hoy")
        self.toca("KuCoin")
        self.toca("Cancelar")
        self.di("/gasto")
        self.toca("Hoy")
        self.assertTrue(self.tg.botones()[0][0].startswith("KuCoin"))

    def test_ingreso_y_fecha_escrita(self):
        self.di("/ingreso")
        self.di("15/09")
        self.toca("PayPal")
        self.toca("Facebook")
        self.toca("USD")
        self.di("pago de septiembre")
        self.di("1943")
        self.toca("Guardar")
        f = self.movs[0]
        self.assertEqual((f["Tipo"], f["Categoría"], f["Medio de pago"], f["Moneda"], f["Fecha"][5:]),
                         ("Ingreso", "Facebook", "PayPal", "USD", "09-15"))

    def test_boton_otra_fecha_pide_escribirla(self):
        self.di("/gasto")
        t = self.toca("Otra fecha")
        self.assertIn("Escribe la fecha", t)
        t = self.di("15/09/2025")                # con año: no asume el actual
        self.assertIn("¿De qué cuenta sale?", t)
        self.toca("Interbank")
        self.toca("Débito")
        for b in ("Supermercado", "PEN", "Omitir"):
            self.toca(b)
        self.di("80")
        self.toca("Guardar")
        self.assertEqual(self.movs[0]["Fecha"], "2025-09-15")

    def test_otra_fecha_sigue_aceptando_un_boton_si_te_arrepientes(self):
        self.di("/gasto")
        self.toca("Otra fecha")
        t = self.toca("Ayer")                     # el boton de "otra fecha" no tapa los demas
        self.assertIn("¿De qué cuenta sale?", t)

    def test_ahorro_a_una_meta(self):
        self.di("/meta Fondo de emergencia 20000")
        self.di("/ahorro")
        self.toca("Hoy")
        self.toca("Fondo de emergencia")
        self.toca("Interbank")
        self.toca("PEN")
        self.di("500")
        self.toca("Guardar")
        self.assertEqual(self.n.dbs["db-met"][0]["Ahorrado S/"], 500)
        self.assertEqual(self.movs[0]["Categoría"], "Fondo de emergencia")

    def test_cancelar_y_boton_viejo(self):
        self.di("/gasto")
        viejo = self.tg.data_de("Hoy")
        self.toca("Hoy")
        self.bot.procesar(boton(viejo))
        self.assertIn("pregunta anterior", self.tg.enviados[-2][1])
        self.di("/cancelar")
        self.assertIn("Cancelado", self.tg.ultimo)
        self.assertEqual(self.movs, [])

    def test_cuenta_inversion_no_es_gasto(self):
        """Las filas de la hoja 2025 traen Cuenta=Inversión (la plata del depa): no son gasto.
        El formulario ya no pregunta la cuenta, pero esas filas viejas siguen contando bien."""
        F.guardar_movimiento(self.n, BASES, Movimiento(
            tipo="Gasto", monto=2174, descripcion="Autovalúo depa", categoria="Vivienda",
            medio="Interbank", cuenta="Inversión"), origen="Hoja 2025")
        m = F.mes()
        r = F.resumir(F.movimientos(self.n, BASES, m.desde, m.hasta), m)
        self.assertEqual((r.gastos, r.inversion), (0, 2174))

    def test_el_formulario_de_gasto_ya_no_pregunta_la_cuenta(self):
        """Confundía: "¿A qué cuenta va?" no era el banco, y el banco se pregunta justo después."""
        self.di("/gasto")
        self.toca("Hoy")
        self.assertNotIn("¿A qué cuenta va?", self.tg.ultimo)
        nombres = [t for t, _ in self.tg.botones()]
        self.assertIn("Interbank", nombres)
        self.assertNotIn("Salud", nombres)

    def _gasto(self, medio, tarjeta=None, monto="100", moneda="PEN", cuotas="Un solo pago"):
        self.di("/gasto")
        for b in ("Hoy", medio):
            self.toca(b)
        if tarjeta:
            self.toca(tarjeta)
        if tarjeta == "Crédito":
            self.toca(cuotas)
        for b in ("Supermercado", moneda, "Omitir"):
            self.toca(b)
        self.di(monto)
        return self.toca("Guardar")

    def test_credito_suma_a_la_deuda_de_la_tarjeta(self):
        self.di("/deuda Banco Falabella 10900")
        t = self._gasto("Falabella", "Crédito")
        self.assertIn("se sumó a Banco Falabella. Ahora debes S/ 11,000.00", t)
        self.assertEqual(self.movs[0]["Tarjeta"], "Crédito")
        self.assertEqual(len(self.n.dbs["db-deu"]), 1)
        self.assertEqual(self.n.dbs["db-deu"][0]["Saldo"], 11000)
        self.di("/deshacer")
        self.assertEqual(self.n.dbs["db-deu"][0]["Saldo"], 10900)
        self.assertEqual(self.movs, [])

    def test_credito_crea_la_deuda_si_no_existe(self):
        t = self._gasto("BBVA", "Crédito", "250")
        self.assertIn("creé la deuda Tarjeta BBVA", t)
        d = self.n.dbs["db-deu"][0]
        self.assertEqual((d["Deuda"], d["Tipo"], d["Saldo"], d["Estado"], d["Acreedor"]),
                         ("Tarjeta BBVA", "Tarjeta de crédito", 250, "Activa", "BBVA"))
        self._gasto("BBVA", "Crédito", "50")
        self.assertEqual((len(self.n.dbs["db-deu"]), self.n.dbs["db-deu"][0]["Saldo"]), (1, 300))

    def test_credito_en_otra_moneda_y_tarjeta_pagada(self):
        F.fijar_tipo_de_cambio("RUB", 0.05)
        self.di("/deuda Tarjeta T-Bank 1000 rub")
        self.di("/pago t-bank 1000")
        self.assertEqual(self.n.dbs["db-deu"][0]["Estado"], "Pagada")
        self._gasto("T-Bank", "Crédito", "10", "PEN")        # S/ 10 = 200 RUB
        d = self.n.dbs["db-deu"][0]
        self.assertEqual((d["Saldo"], d["Estado"]), (200, "Activa"))

    def test_debito_y_efectivo_no_tocan_deudas(self):
        self._gasto("Interbank", "Débito")
        self.assertEqual(self.movs[0]["Tarjeta"], "Débito")
        self.di("/gasto")
        for b in ("Hoy", "Efectivo"):
            self.toca(b)
        self.assertIn("¿Qué categoría?", self.tg.ultimo)    # efectivo no pregunta credito o debito
        self.assertEqual(self.n.dbs["db-deu"], [])

    def test_corregir_medio_a_tarjeta_pregunta_credito(self):
        self.di("/gasto")
        for b in ("Hoy", "Efectivo", "Supermercado", "PEN", "Omitir"):
            self.toca(b)
        self.di("40")
        self.toca("Corregir")
        self.assertNotIn("Tarjeta", [t for t, _ in self.tg.botones()])
        self.toca("Medio de pago")
        self.toca("SIP")
        self.assertIn("¿Crédito o débito?", self.tg.ultimo)
        t = self.toca("Crédito")
        self.assertIn("revisa antes de guardar", t)
        self.assertIn("Tarjeta: <b>Crédito</b>", t)
        self.toca("Guardar")
        self.assertEqual(self.n.dbs["db-deu"][0]["Deuda"], "Banco SIP")

    def test_rapido_con_la_palabra_credito(self):
        t = self.di("45 almuerzo cmr credito")
        self.assertIn("Banco Falabella", t)
        self.assertEqual(self.movs[0]["Descripción"], "Almuerzo")
        self.di("30 taxi credito")                          # sin tarjeta: no hay a que deuda sumarlo
        self.assertEqual(len(self.n.dbs["db-deu"]), 1)

    def test_medios_nuevos(self):
        self.di("/gasto")
        self.toca("Hoy")
        nombres = [t for t, _ in self.tg.botones()]
        for m in ("T-Bank", "Falabella", "SIP", "KuCoin"):
            self.assertIn(m, nombres)
        for m in ("CMR", "Tinkoff", "Ripley", "Scotiabank", "Paxful"):
            self.assertNotIn(m, nombres)
        self.toca("KuCoin")
        self.assertIn("¿Qué categoría?", self.tg.ultimo)    # KuCoin no es tarjeta

    def test_menu_tiene_los_formularios(self):
        self.di("/start")
        self.bot.procesar(boton(self.tg.data_de("Gasto")))
        self.assertIn("¿Qué fecha?", self.tg.ultimo)


class CuentasYAhorro(Base):
    """El ingreso sube la cuenta donde entra, el gasto (no a credito) la baja, y al cobrar se ofrece ahorrar."""

    def cuenta(self, nombre):
        return next(f for f in self.n.dbs["db-pat"] if f["Nombre"] == nombre)

    def test_ingreso_y_gasto_mueven_la_cuenta(self):
        F.fijar_tipo_de_cambio("USD", 3.38)
        self.di("/activo Interbank dólares 1497 usd")
        self.di("/activo Interbank soles 463")
        self.di("+100 usd facebook interbank")
        self.assertIn("Interbank dólares ahora tiene S/ 5,397.86 · $ 1,597.00", self.tg.enviados[-2][1])
        self.assertEqual(self.cuenta("Interbank dólares")["Valor"], 1597)
        self.assertEqual(self.cuenta("Interbank soles")["Valor"], 463)      # la de soles no se toca
        t = self.di("63 almuerzo interbank")
        self.assertIn("Interbank soles ahora tiene S/ 400.00", t)
        self.di("/deshacer")
        self.assertEqual(self.cuenta("Interbank soles")["Valor"], 463)

    def test_credito_y_sin_cuenta_no_mueven(self):
        self.di("/activo Falabella 500")
        self.di("50 almuerzo falabella credito")
        self.assertEqual(self.cuenta("Falabella")["Valor"], 500)
        t = self.di("50 almuerzo bbva")
        self.assertIn("/activo BBVA 1000 pen", t)
        self.assertEqual(len(self.n.dbs["db-pat"]), 1)

    def test_retirar_efectivo_pasa_del_banco_al_efectivo(self):
        F.fijar_tipo_de_cambio("USD", 3.38)
        self.di("/activo Interbank soles 463")
        self.di("/activo Interbank dólares 1497 usd")
        self.di("/start")
        self.toca("Retirar efectivo")
        self.toca("Interbank soles")
        self.di("200")
        self.assertEqual(self.cuenta("Interbank soles")["Valor"], 263)
        self.assertEqual(self.cuenta("Efectivo")["Valor"], 200)
        self.assertEqual(self.cuenta("Efectivo")["Tipo"], "Efectivo y bancos")
        self.assertEqual(len(self.movs), 0)                                  # no es un gasto
        self.di("/retirar")
        self.toca("Interbank soles")
        self.di("50")
        self.assertEqual(self.cuenta("Efectivo")["Valor"], 250)
        self.di("/retirar")
        self.assertFalse(any(t.startswith("🏦 Efectivo") for t, _ in self.tg.botones()))   # no se retira del efectivo
        self.toca("Interbank dólares")
        self.di("100")
        self.assertEqual(self.cuenta("Interbank dólares")["Valor"], 1397)
        self.assertEqual(self.cuenta("Efectivo dólares")["Valor"], 100)
        self.toca("Deshacer retiro")
        self.assertEqual(self.cuenta("Interbank dólares")["Valor"], 1497)
        self.assertEqual(self.cuenta("Efectivo dólares")["Valor"], 0)
        t = self.di("30 almuerzo efectivo")
        self.assertIn("Efectivo ahora tiene S/ 220.00", t)

    def test_plin_y_yape_salen_de_interbank(self):
        self.di("/activo Interbank soles 463")
        self.di("/activo BCP 300")
        self.assertIn("Interbank soles ahora tiene S/ 443.00", self.di("20 taxi plin"))
        self.assertIn("Interbank soles ahora tiene S/ 428.00", self.di("15 menu yape"))
        self.assertEqual(self.movs[-1]["Medio de pago"], "Yape")                # el medio queda como Yape
        self.assertEqual(self.cuenta("BCP")["Valor"], 300)                      # BCP no se toca

    def test_yape_que_salio_de_bcp(self):
        self.di("/activo Interbank soles 463")
        self.di("/activo BCP 300")
        self.di("15 menu yape")
        self.assertEqual(self.cuenta("Interbank soles")["Valor"], 448)
        t = self.toca("Salió de BCP")
        self.assertIn("Interbank soles vuelve a S/ 463.00", t)
        self.assertEqual(self.cuenta("Interbank soles")["Valor"], 463)
        self.assertEqual(self.cuenta("BCP")["Valor"], 285)
        self.di("/deshacer")                                                   # deshacer devuelve a BCP
        self.assertEqual(self.cuenta("BCP")["Valor"], 300)
        self.di("20 taxi plin")
        self.assertFalse(any("Salió de" in t for t, _ in self.tg.botones()))  # Plin siempre es Interbank

    def test_retirar_sin_cuentas_y_cancelar(self):
        self.assertIn("/activo", self.di("/retirar"))
        self.di("/activo BCP 100")
        self.di("/retirar")
        self.toca("Cancelar")
        self.assertEqual(self.cuenta("BCP")["Valor"], 100)

    def test_pagate_primero_20_por_ciento_a_una_meta(self):
        self.di("/meta Emergencia 10000")
        self.di("+3000 sueldo")
        self.assertIn("¿Separas algo para ahorro?", self.tg.ultimo)
        self.toca("20%")
        self.toca("Emergencia")
        ahorro = self.movs[-1]
        self.assertEqual((ahorro["Tipo"], ahorro["Monto"], ahorro["Categoría"]), ("Ahorro", 600, "Fondo de emergencia"))
        self.assertEqual(self.n.dbs["db-met"][0]["Ahorrado S/"], 600)

    def test_otro_monto_y_ahorro_general(self):
        self.di("+3000 sueldo")
        self.toca("Otro monto")
        self.assertIn("número", self.di("mucho"))
        self.di("250")
        self.toca("Ahorro general")
        self.assertEqual((self.movs[-1]["Monto"], self.movs[-1]["Categoría"]), (250, "Ahorro general"))
        self.assertEqual(len(self.movs), 2)
        self.di("45 almuerzo")                 # despues de elegir, lo escrito vuelve a ser un gasto
        self.assertEqual(self.movs[-1]["Tipo"], "Gasto")

    def test_no_esta_vez(self):
        self.di("+3000 sueldo")
        self.toca("No esta vez")
        self.assertEqual(len(self.movs), 1)
        self.di("+500 sueldo")
        self.di("/cancelar")
        self.assertIn("No separo nada", self.tg.ultimo)


class Excel(Base):
    def test_excel_con_graficos(self):
        from io import BytesIO
        from openpyxl import load_workbook
        F.fijar_tipo_de_cambio("USD", 3.38)
        F.fijar_tipo_de_cambio("RUB", 0.0428)
        self.di("/deuda Banco SIP 16224")
        self.di("/deuda Tarjeta T-Bank 21756 rub")
        self.di("/activo Interbank dólares 1497 usd")
        self.di("/meta Fondo de emergencia 17240")
        self.di("/presupuesto supermercado 855")
        self.di("+3000 sueldo")
        self.di("120 supermercado")
        self.di("45 almuerzo")
        self.di("/excel")
        chat, nombre, contenido, texto = self.tg.documentos[-1]
        self.assertTrue(nombre.startswith("Finanzas ") and nombre.endswith(".xlsx"))
        wb = load_workbook(BytesIO(contenido))
        self.assertEqual(wb.sheetnames, ["Resumen", "Deudas", "Cuentas", "Metas", "Presupuesto", "Por mes", "Categorías", "Movimientos"])
        self.assertEqual(wb["Deudas"]["A2"].value, "Banco SIP")
        self.assertEqual(wb["Deudas"]["G3"].value, 21756)                 # T-Bank en rublos
        self.assertEqual(wb["Cuentas"]["F2"].value, F.en_rublos(1497 * 3.38))
        self.assertEqual(wb["Movimientos"].max_row, 4)                    # cabecera + 3 movimientos
        resumen = {wb["Resumen"].cell(row=k, column=1).value: wb["Resumen"].cell(row=k, column=2).value for k in range(5, 17)}
        self.assertEqual(resumen["📊 Patrimonio neto"], round(1497 * 3.38 - 16224 - 21756 * 0.0428, 2))
        for hoja in ("Resumen", "Deudas", "Cuentas", "Metas", "Presupuesto", "Por mes", "Categorías"):
            self.assertTrue(wb[hoja]._charts, hoja)

    def test_excel_muestra_el_limite(self):
        from io import BytesIO
        from openpyxl import load_workbook
        F.fijar_tipo_de_cambio("RUB", 0.05)
        self.di("/limite 1500 rub")
        self.di("1200 rub supermercado")
        self.di("/excel")
        ws = load_workbook(BytesIO(self.tg.documentos[-1][2]))["Resumen"]
        filas = {ws.cell(row=k, column=1).value: [ws.cell(row=k, column=c).value for c in range(2, 11)] for k in range(1, 30)}
        self.assertEqual(filas["Hoy"][2], 1500)        # puedes ₽
        self.assertEqual(filas["Hoy"][5], 1200)        # gastado ₽
        self.assertEqual(filas["Esta semana"][2], 10500)

    def test_excel_vacio_no_falla(self):
        self.di("/excel")
        self.assertEqual(len(self.tg.documentos), 1)

    def test_boton_excel(self):
        self.di("/start")
        self.toca("Excel")
        self.assertEqual(len(self.tg.documentos), 1)


class PagarConBotones(Base):
    def deuda(self, nombre):
        return next(f for f in self.n.dbs["db-deu"] if f["Deuda"] == nombre)

    def cuenta(self, nombre):
        return next(f for f in self.n.dbs["db-pat"] if f["Nombre"] == nombre)

    def test_cuota_y_cuenta_de_donde_salio(self):
        self.di("/deuda Banco Falabella 15751")
        self.deuda("Banco Falabella")["Cuota mensual"] = 1374
        self.di("/activo Interbank soles 2000")
        self.di("/deudas")
        self.toca("Pagar Banco Falabella")
        self.assertIn("¿Cuánto pagaste?", self.tg.ultimo)
        self.toca("Cuota")
        self.assertIn("Te queda: <b>S/ 14,377.00", self.tg.enviados[-2][1])
        self.assertIn("¿De qué cuenta salió el pago?", self.tg.ultimo)
        self.toca("Interbank soles")
        self.assertIn("Interbank soles ahora tiene S/ 626.00", self.tg.ultimo)
        self.assertEqual((self.deuda("Banco Falabella")["Saldo"], self.cuenta("Interbank soles")["Valor"]), (14377, 626))
        self.assertEqual(self.movs, [])                       # pagar una deuda no es un gasto nuevo

    def test_otro_monto_desde_cuenta_en_dolares(self):
        F.fijar_tipo_de_cambio("USD", 3.38)
        self.di("/deuda Multa por no ir a votar 200")
        self.di("/activo Interbank dólares 1497 usd")
        self.di("/pago")
        self.toca("Pagar Multa")
        self.toca("Otro monto")
        self.assertIn("número", self.di("mucho"))
        self.di("200")
        self.assertIn("pagada por completo", self.tg.enviados[-2][1])
        self.toca("Interbank dólares")
        self.assertEqual(self.cuenta("Interbank dólares")["Valor"], round(1497 - 200 / 3.38, 2))

    def test_todo_sin_descontar_y_cancelar(self):
        self.di("/deuda Luis 2941")
        self.di("/activo SIP 51")
        self.di("/deudas")
        self.toca("Pagar Luis")
        self.toca("Cancelar")
        self.assertEqual(self.deuda("Luis")["Saldo"], 2941)
        self.di("/deudas")
        self.toca("Pagar Luis")
        self.toca("Todo")
        self.toca("No descontar")
        self.assertEqual((self.deuda("Luis")["Estado"], self.cuenta("SIP")["Valor"]), ("Pagada", 51))

    def test_escrito_tambien_pregunta_la_cuenta(self):
        self.di("/deuda Janet 3800")
        self.di("/activo Interbank soles 463")
        self.di("/pago janet 300")
        self.assertIn("¿De qué cuenta salió el pago?", self.tg.ultimo)
        self.di("45 almuerzo")                                 # seguir anotando no se rompe
        self.assertEqual(self.movs[-1]["Tipo"], "Gasto")


class LimiteDiaADia(Base):
    def setUp(self):
        super().setUp()
        F.fijar_tipo_de_cambio("RUB", 0.05)

    def test_sin_limite_explica(self):
        self.assertIn("Aún no tienes límite", self.di("/limite"))
        self.assertNotIn("📏", self.di("45 almuerzo"))

    def test_hoy_semana_mes(self):
        F.fijar_tipo_de_cambio("USD", 4.0)
        self.assertIn("S/ 75.00 · $ 18.75 · ₽ 1,500 por día", self.di("/limite 1500 rub"))
        t = self.di("1200 rub supermercado")
        self.assertIn("🟡 Quedan hoy: S/ 15.00 · $ 3.75 · ₽ 300", t)      # 80%: amarillo
        self.assertIn("🟢 Quedan en la semana: S/ 465.00 · $ 116.25 · ₽ 9,300", t)
        dias_mes = F.mes().dias
        self.assertIn("Quedan en el mes: S/ {:,.2f}".format((1500 * dias_mes - 1200) * 0.05), t)
        t = self.di("55000 rub alquiler departamento")       # Vivienda: gasto fijo, no cuenta
        self.assertEqual(self.movs[-1]["Categoría"], "Vivienda")
        self.assertNotIn("Quedan hoy", t)
        t = self.di("500 rub taxi")
        self.assertIn("🔴 Te pasaste hoy: S/ 10.00 · $ 2.50 · ₽ 200", t)
        h = self.di("/hoy")
        self.assertIn("Día a día", h)
        self.assertIn("Gastado: S/ 85.00 · $ 21.25 · ₽ 1,700", h)
        self.assertIn("Te pasaste: S/ 10.00", h)
        sem = self.di("/semana")
        self.assertIn("Límite: S/ 525.00 · $ 131.25 · ₽ 10,500", sem)

    def test_inicio_muestra_el_limite_arriba(self):
        t = self.di("/start")
        # El ejemplo sale del perfil: antes estaba escrito a mano y le proponia "1500 rub"
        # a alguien que lleva todo en soles.
        self.assertIn("/limite %s" % C.LIMITE_EJEMPLO, t)
        self.assertNotIn("como hablas", t)
        self.di("/limite 1500 rub")
        self.di("1200 rub supermercado")
        self.di("/deuda Banco SIP 16224")
        self.di("/meta Pasajes 10140")
        t = self.di("/start")
        primeras = t.split("\n")[:6]
        self.assertEqual(primeras[0], "📏 Quedan hoy: S/ 15.00 · $ 4.00 · ₽ 300")   # lo primero que se ve
        self.assertIn("Finanzas", primeras[1])
        self.assertIn("Para gastar en el día a día", primeras[3])
        self.assertIn("<b>Hoy</b>", primeras[4])
        self.assertIn("Gastado: S/ 60.00", primeras[5])
        self.assertIn("Deudas: <b>S/ 16,224.00", t)
        self.assertIn("Pasajes 0%", t)
        self.assertTrue(any("Ajustar" in x for x, _ in self.tg.botones()))   # el menu sigue abajo
        self.assertIn("/gasto", self.di("/ayuda"))

    def test_start_no_fija_nada(self):
        self.di("/limite 1500 rub")
        self.di("/start")
        self.di("100 rub cafe")
        self.assertFalse(hasattr(self.tg, "fijados"))
        self.assertIn("Quedan hoy", self.tg.enviados[-2][1] if "Quedan hoy" not in self.tg.ultimo else self.tg.ultimo)

    def test_quitar(self):
        self.di("/limite 64")
        self.assertIn("S/ 64.00 · $", self.di("/limite"))
        self.assertIn("Quité el límite", self.di("/limite 0"))
        self.assertIn("Aún no tienes límite", self.di("/limite"))


class PresupuestoAnualYFuera(Base):
    def setUp(self):
        super().setUp()
        import formularios
        self._fa = formularios.AJUSTES
        formularios.AJUSTES = F.AJUSTES

    def tearDown(self):
        import formularios
        formularios.AJUSTES = self._fa
        super().tearDown()

    def test_mensual_y_anual_separados(self):
        self.di("/presupuesto suscripciones 100")
        self.assertIn("al año", self.di("/presupuesto suscripciones anual 600"))
        pre = self.n.dbs["db-pre"][0]
        self.assertEqual((pre["Mensual S/"], pre["Anual S/"]), (100, 600))
        self.di("450 icloud anual")
        t = self.tg.enviados[-2][1]                              # el ultimo pregunta si es suscripcion nueva
        self.assertEqual((self.movs[-1]["Categoría"], self.movs[-1]["Frecuencia"]), ("Suscripciones", "Anual"))
        self.assertEqual(self.movs[-1]["Descripción"], "Icloud")
        self.assertIn("Pagos anuales de Suscripciones: S/ 450.00 de S/ 600.00", t)
        t = self.di("68 claude pro suscripcion")                # mensual: no se mezcla con el anual
        self.assertNotIn("Pasaste", t)
        p = self.di("/presupuesto")
        self.assertIn("S/ 68.00 de S/ 100.00", p)
        self.assertIn("Pagos anuales de", p)
        self.assertIn("S/ 450.00 de S/ 600.00", p)
        self.di("200 vpn anual suscripcion")
        self.assertIn("🔴 Pasaste el presupuesto anual", self.tg.enviados[-2][1])

    def test_formulario_pregunta_mensual_o_anual(self):
        self.di("/presupuesto vivienda 100")
        self.di("/presupuesto vivienda anual 600")
        self.di("/gasto")
        for b in ("Hoy", "Efectivo", "Vivienda"):
            self.toca(b)
        self.assertIn("pago anual", self.tg.ultimo)
        self.toca("Anual")
        for b in ("PEN", "Omitir"):
            self.toca(b)
        self.di("120")
        self.assertIn("Pago: <b>Anual</b>", self.tg.ultimo)
        self.toca("Guardar")
        self.assertEqual(self.movs[-1]["Frecuencia"], "Anual")
        self.di("/gasto")
        for b in ("Hoy", "Efectivo", "Supermercado"):   # sin tope anual: no pregunta
            self.toca(b)
        self.assertIn("¿En qué moneda?", self.tg.ultimo)

    def test_fuera_del_presupuesto(self):
        self.di("/presupuesto supermercado 800")
        t = self.di("150 consulta medica")
        self.assertEqual(self.movs[-1]["Categoría"], "Citas médicas")
        self.assertIn("⚠️ Fuera del presupuesto: Citas médicas", t)
        self.assertNotIn("Fuera del presupuesto", self.di("100 supermercado"))
        self.di("/limite 64")
        self.assertNotIn("Fuera del presupuesto", self.di("30 almuerzo"))    # dia a dia: lo controla el limite
        self.assertIn("⚠️ <b>Fuera del presupuesto</b>: Citas médicas S/ 150.00 · total S/ 150.00", self.di("/mes"))
        self.assertIn("fuera del presupuesto", self.di("/presupuesto"))

    def test_sin_presupuesto_no_marca_nada(self):
        self.assertNotIn("Fuera del presupuesto", self.di("150 consulta medica"))


class Suscripciones(Base):
    def sus(self, nombre):
        return next(f for f in self.n.dbs["db-sus"] if f["Suscripción"] == nombre)

    def test_nueva_mensual_y_despues_la_reconoce(self):
        F.fijar_tipo_de_cambio("USD", 3.38)
        self.di("/presupuesto suscripciones 500")
        self.di("20 usd claude pro")
        self.assertIn("es una suscripción nueva", self.tg.ultimo)
        t = self.toca("Mensual")
        self.assertIn("Agregué <b>Claude pro</b> (mensual)", t)
        self.assertIn("S/ 67.60 al mes + S/ 0.00 al año", t)
        self.assertIn("🟢 Máximo: S/ 500.00 al mes · quedan S/ 432.40", t)
        s = self.sus("Claude pro")
        self.assertEqual((s["Cada (meses)"], s["Estado"]), (1, "Activa"))
        self.assertEqual(s["Próximo pago"], F.sumar_meses(F.hoy(), 1).isoformat())
        n = len(self.tg.enviados)
        self.di("20 usd claude")                       # la segunda vez no pregunta
        self.assertIn("🔁 Claude pro · mensual · próximo pago", self.tg.ultimo)
        self.assertNotIn("suscripción nueva", " ".join(t for _, t, _ in self.tg.enviados[n:]))
        self.assertEqual(len(self.n.dbs["db-sus"]), 1)

    def test_anual_va_al_tope_anual_y_no_infla_el_mes(self):
        self.di("/presupuesto suscripciones 500")
        self.di("150 terabox")
        self.toca("Anual")
        self.assertEqual(self.movs[-1]["Frecuencia"], "Anual")
        self.assertEqual(self.n.dbs["db-pre"][0]["Anual S/"], 150)
        self.assertEqual(self.n.dbs["db-pre"][0]["Mensual S/"], 500)   # el maximo no se toca
        self.assertIn("S/ 0.00 de S/ 500.00", self.di("/presupuesto"))

    def test_cada_n_meses_y_sin_nombre(self):
        self.di("/gasto")
        for b in ("Hoy", "Efectivo", "Suscripciones", "PEN", "Omitir"):
            self.toca(b)
        self.di("90")
        self.toca("Guardar")
        self.toca("Otro (meses)")
        self.assertIn("número", self.di("muchos"))
        self.di("3")
        self.assertIn("¿Cómo se llama", self.tg.ultimo)
        self.assertIn("cada 3 meses", self.di("Gimnasio app"))
        s = self.sus("Gimnasio app")
        self.assertEqual((s["Cada (meses)"], s["Por mes S/"]), (3, 30))
        self.assertEqual(self.n.dbs["db-pre"][0]["Anual S/"], 360)

    def test_pasarse_del_maximo_pago_unico_y_cancelar(self):
        self.di("/presupuesto suscripciones 50")
        self.di("80 netflix")
        self.assertIn("🔴 Máximo: S/ 50.00 al mes · te pasas por S/ 30.00", self.toca("Mensual"))
        self.di("40 adobe")
        self.toca("Pago único")
        self.assertEqual(len(self.n.dbs["db-sus"]), 1)
        self.assertIn("Netflix", self.di("/suscripciones"))
        self.assertIn("Cancelé Netflix", self.di("/suscripcion cancelar netflix"))
        self.assertEqual(self.sus("Netflix")["Estado"], "Cancelada")
        self.assertIn("Todavía no hay", self.di("/suscripciones"))

    def test_aviso_de_renovacion_en_el_resumen_diario(self):
        self.di("20 claude")
        self.toca("Mensual")
        self.sus("Claude")["Próximo pago"] = (F.hoy() + F.timedelta(days=2)).isoformat()
        self.assertIn("🔁 Claude se renueva el", self.di("/hoy"))


class VerYAjustar(Base):
    def test_ver_muestra_las_opciones(self):
        self.di("/start")                                     # todo esta en la pantalla principal
        nombres = [t for t, _ in self.tg.botones()]
        for x in ("Límite", "Presupuesto", "Deudas", "Patrimonio", "Metas", "Suscripciones", "Excel", "Consejos"):
            self.assertTrue(any(x in n for n in nombres), x)
        self.assertIn("Límite del día a día", self.toca("Límite"))

    def test_ajustar_pide_el_dato_y_lo_guarda(self):
        F.fijar_tipo_de_cambio("RUB", 0.05)
        self.di("/start")
        self.bot.procesar(boton("m:ajustar"))
        self.assertIn("¿Cuánto puedes gastar por día", self.toca("Límite diario"))
        self.assertIn("₽ 1,500 por día", self.di("1500 rub"))
        self.bot.procesar(boton("m:ajustar"))
        self.toca("Deuda nueva")
        self.di("Tarjeta BBVA 1200")
        self.assertEqual(self.n.dbs["db-deu"][0]["Deuda"], "Tarjeta BBVA")
        self.bot.procesar(boton("m:ajustar"))
        self.toca("Saldo de una cuenta")
        self.di("T-Bank 25000 rub")
        self.assertEqual((self.n.dbs["db-pat"][0]["Nombre"], self.n.dbs["db-pat"][0]["Moneda"]), ("T-Bank", "RUB"))
        self.di("45 almuerzo")                                # despues vuelve a anotar normal
        self.assertEqual(self.movs[-1]["Tipo"], "Gasto")

    def test_ajustar_cancelar_y_pagar(self):
        self.di("/deuda Luis 2941")
        self.di("/start")
        self.bot.procesar(boton("m:ajustar"))
        self.toca("Meta de ahorro")
        self.toca("Cancelar")
        self.di("45 almuerzo")
        self.assertEqual(self.movs[-1]["Tipo"], "Gasto")
        self.assertEqual(self.n.dbs["db-met"], [])
        self.di("/start")
        self.bot.procesar(boton("m:ajustar"))
        self.toca("Pagar una deuda")
        self.assertIn("¿A qué deuda le pagaste?", self.tg.ultimo)


class RecordatoriosYPlan(Base):
    def rec(self, nombre, dia, tipo="Otro", monto=None, moneda="PEN", categoria=None, deuda=""):
        from notion import p_number, p_select, p_text, p_title
        props = {"Recordatorio": p_title(nombre), "Día": p_number(dia), "Tipo": p_select(tipo), "Moneda": p_select(moneda),
                 "Estado": p_select("Activo"), "Deuda": p_text(deuda)}
        if monto:
            props["Monto"] = p_number(monto)
        if categoria:
            props["Categoría"] = p_select(categoria)
        return self.n.crear_pagina("db-rec", props)["id"]

    def test_avisos_del_dia_y_botones(self):
        import avisos
        hoy = F.hoy()
        self.rec("Retirar dinero de Payoneer", hoy.day, "Retiro")
        self.rec("Pagar servicios", hoy.day, "Pago", 350, "PEN", "Servicios")
        self.rec("Otro día", (hoy.day % 28) + 1, "Otro")
        msgs = avisos.mensajes(self.n, self.bot.bases)
        textos = [t for t, _ in msgs]
        self.assertTrue(any("Retirar dinero de Payoneer" in t for t in textos))
        self.assertFalse(any("Otro día" in t for t in textos))
        pago = next(b for t, b in msgs if "Pagar servicios" in t)
        self.bot.procesar(boton(pago[0][0][1]))                  # ✅ Pagado S/ 350
        self.assertEqual((self.movs[-1]["Categoría"], self.movs[-1]["Monto"]), ("Servicios", 350))
        retiro = next(b for t, b in msgs if "Payoneer" in t)
        self.bot.procesar(boton(retiro[0][1][1]))               # ⏰ Mañana
        self.assertIn("Te lo recuerdo mañana", self.tg.ultimo)
        textos = [t for t, _ in avisos.mensajes(self.n, self.bot.bases)]
        self.assertFalse(any("Pagar servicios" in t for t in textos))   # ya esta hecho este mes
        self.assertFalse(any("Payoneer" in t for t in textos))          # pospuesto para mañana

    def test_fin_de_mes_y_cuota_de_banco(self):
        self.di("/deuda Banco Falabella 15751")
        self.n.dbs["db-deu"][0]["Cuota mensual"] = 1374
        self.di("/activo Interbank soles 5000")
        self.rec("Cuota Banco Falabella", 31, "Deuda", 1374, "PEN", deuda="Banco Falabella")
        r = F.recordatorios(self.n, self.bot.bases)[0]
        fin = F.mes().hasta
        self.assertEqual(F.dia_del_mes(31, fin), fin.day)       # el 31 cae el ultimo dia del mes
        t = self.di("/pagos")
        self.assertIn("Cuota Banco Falabella", t)
        self.toca("Pagar")
        self.assertEqual(self.n.dbs["db-deu"][0]["Saldo"], 15751 - 1374)
        self.assertIn("¿De qué cuenta salió el pago?", self.tg.ultimo)
        self.assertIn("✅ Cuota Banco Falabella", self.di("/pagos"))

    def test_proxima_fecha_para_el_calendario(self):
        hoy = F.hoy()
        self.rec("Retirar dinero de PayPal", 23, "Retiro")
        F.recordatorios(self.n, self.bot.bases)
        fila = self.n.dbs["db-rec"][0]
        self.assertEqual(fila["Próxima fecha"], hoy.replace(day=F.dia_del_mes(23, hoy)).isoformat())
        F.marcar_hecho(self.n, F.recordatorios(self.n, self.bot.bases)[0])
        siguiente = F.sumar_meses(hoy.replace(day=1), 1)
        self.assertEqual(fila["Próxima fecha"], siguiente.replace(day=F.dia_del_mes(23, siguiente)).isoformat())
        self.assertEqual(F.proxima_fecha(31, "", F.date(2027, 2, 10)), F.date(2027, 2, 28))

    def test_proyeccion(self):
        F.fijar_tipo_de_cambio("RUB", 0.05)
        self.rec("Apartamento", 28, "Pago", 2000, "PEN", "Vivienda")
        self.di("/limite 20")
        self.di("+3000 sueldo")
        self.toca("No esta vez")
        self.di("100 supermercado")
        p = F.proyeccion(self.n, self.bot.bases)
        dias = (F.mes().hasta - F.hoy()).days
        self.assertEqual(p["cierre"], round(3000 - 100 - 2000 - 20 * dias, 2))
        self.assertIn("cierras el mes con", self.di("/proyeccion"))
        self.assertIn("cierras el mes con", self.di("/start"))

    def test_plan_de_deudas(self):
        lista = [{"deuda": "A", "saldo_s": 1000, "cuota": 100, "moneda": "PEN", "tasa": 0},
                 {"deuda": "B", "saldo_s": 300, "cuota": 0, "moneda": "PEN", "tasa": 0}]
        base = F.plan_deudas(lista, 0)
        self.assertEqual((base["meses"], base["sin_pagar"]), (13, []))   # la cuota de A pasa a B al terminar
        self.assertEqual(F.plan_deudas([lista[1]], 0)["sin_pagar"], ["B"])   # sin cuota ni extra no termina
        p = F.plan_deudas(lista, 100)
        self.assertEqual(p["fin"]["B"], 3)                      # el extra va primero a la mas chica
        self.assertEqual(p["meses"], 7)                         # 1300 / 200 al mes
        con_tasa = F.plan_deudas([{"deuda": "C", "saldo_s": 1200, "cuota": 100, "moneda": "PEN", "tasa": 0.12}], 0)
        self.assertGreater(con_tasa["meses"], 12)
        self.assertGreater(con_tasa["intereses"], 0)
        self.di("/deuda Banco SIP 16224")
        self.n.dbs["db-deu"][0]["Cuota mensual"] = 1500
        t = self.di("/plan 300 usd")
        self.assertIn("Solo con las cuotas", t)
        self.assertIn("Con $ 300.00 extra al mes", t)

    def test_ingresos_por_fuente_y_grafico(self):
        self.di("+1000 usd facebook")
        self.di("+500 freshtunes")
        t = self.di("/ingresos")
        self.assertIn("Facebook", t)
        self.assertIn("Freshtunes", t)
        self.assertIn("Por mes", t)
        self.assertIn("todavía no hay gastos", self.di("/grafico"))
        self.di("120 supermercado")
        self.di("/grafico")
        self.assertTrue(self.tg.fotos[-1][1].startswith("https://quickchart.io/chart?"))

    def test_alerta_de_tipo_de_cambio(self):
        a = F.ajustes()
        h = {}
        for k in range(15):
            h["2026-09-%02d" % (k + 1)] = {"USD": 3.4, "EUR": 3.9, "RUB": 3.4 / 80}
        h["2026-09-20"] = {"USD": 3.4, "EUR": 3.9, "RUB": 3.4 / 86}      # 86 rublos por dolar: +7.5%
        a["historial_tc"] = h
        F._guardar_ajustes(a)
        self.assertIn("El dólar está alto en rublos", F.alerta_cambio())
        h["2026-09-20"] = {"USD": 3.4, "EUR": 3.9, "RUB": 3.4 / 80.5}
        a["historial_tc"] = h
        F._guardar_ajustes(a)
        self.assertIsNone(F.alerta_cambio())


class CorregirMovimientos(Base):
    """Cambiar el monto o borrar cualquier movimiento desde /ultimos, no solo el ultimo."""

    def cuenta(self, nombre):
        return next(f for f in self.n.dbs["db-pat"] if f["Nombre"] == nombre)

    def deuda(self, nombre):
        return next(f for f in self.n.dbs["db-deu"] if f["Deuda"] == nombre)

    def reiniciar(self):
        """Como si el servidor hubiera reiniciado: el bot ya no recuerda nada de lo anotado."""
        self.bot = Bot(self.tg, self.n, BASES, {YO})

    def test_ultimos_numera_y_abre_el_que_se_toca(self):
        self.di("45 almuerzo")
        self.di("20 taxi")
        t = self.di("/ultimos")
        self.assertIn("<b>1.</b>", t)
        self.assertIn("<b>2.</b>", t)
        self.assertIn("Almuerzo", self.toca("2"))      # el 1 es el mas reciente (el taxi); el 2, el almuerzo
        self.di("/ultimos")
        self.assertIn("Taxi", self.toca("1"))

    def test_borrar_un_gasto_viejo_devuelve_la_plata_a_la_cuenta(self):
        self.di("/activo Interbank soles 500")
        self.di("45 almuerzo interbank")
        self.di("20 taxi interbank")
        self.assertEqual(self.cuenta("Interbank soles")["Valor"], 435)
        self.reiniciar()                                # el bot ya no recuerda qué movió cada uno
        self.di("/ultimos")
        self.toca("2")                                  # el almuerzo, que no es el ultimo
        t = self.toca("Borrar")
        self.assertIn("Interbank soles vuelve a S/ 480.00", t)
        self.assertEqual(self.cuenta("Interbank soles")["Valor"], 480)
        self.assertEqual([f["Descripción"] for f in self.movs], ["Taxi"])

    def test_borrar_una_compra_a_credito_vieja_baja_la_deuda(self):
        self.di("250 zapatillas falabella credito")
        self.assertEqual(self.deuda("Banco Falabella")["Saldo"], 250)
        self.reiniciar()
        self.di("/ultimos")
        self.toca("1")
        t = self.toca("Borrar")
        self.assertIn("Banco Falabella vuelve a S/ 0.00", t)
        self.assertEqual(self.deuda("Banco Falabella")["Saldo"], 0)

    def test_cambiar_el_monto_corrige_la_cuenta(self):
        self.di("/activo Interbank soles 500")
        self.di("45 almuerzo interbank")
        self.reiniciar()
        self.di("/ultimos")
        self.toca("1")
        self.toca("Cambiar monto")
        t = self.di("54")
        self.assertIn("S/ 45.00 → <b>S/ 54.00</b>", t)
        self.assertIn("Interbank soles ahora tiene S/ 446.00", t)
        self.assertEqual(self.cuenta("Interbank soles")["Valor"], 446)
        self.assertEqual((self.movs[0]["Monto"], self.movs[0]["Monto S/"]), (54, 54))

    def test_cambiar_el_monto_de_una_compra_a_credito_corrige_la_deuda(self):
        self.di("250 zapatillas falabella credito")
        self.reiniciar()
        self.di("/ultimos")
        self.toca("1")
        self.toca("Cambiar monto")
        t = self.di("199.90")
        self.assertIn("ahora debes S/ 199.90", t)
        self.assertEqual(self.deuda("Banco Falabella")["Saldo"], 199.9)

    def test_cambiar_el_monto_a_dolares(self):
        F.fijar_tipo_de_cambio("USD", 3.40)
        self.di("/activo Interbank dólares 100 usd")
        self.di("20 usd almuerzo interbank")
        self.di("/ultimos")
        self.toca("1")
        self.toca("Cambiar monto")
        t = self.di("25 usd")
        self.assertIn("USD 20.00 → <b>USD 25.00</b>", t)
        self.assertEqual(self.cuenta("Interbank dólares")["Valor"], 75)
        self.assertEqual(self.movs[0]["Monto S/"], 85)

    def test_un_monto_que_no_se_entiende_no_rompe_nada(self):
        self.di("45 almuerzo")
        self.di("/ultimos")
        self.toca("1")
        self.toca("Cambiar monto")
        self.assertIn("solo el monto", self.di("como veinte"))
        self.assertEqual(self.movs[0]["Monto"], 45)
        self.assertIn("dejo como está", self.toca("Cancelar"))


class ComprasEnCuotas(Base):
    """Una compra a credito en N cuotas: la cuota mensual de la tarjeta sale de las compras."""

    def setUp(self):
        super().setUp()
        # Las expectativas de noviembre corresponden a compras hechas en octubre.
        # Fijar ambas fechas evita que el calendario real bloquee las actualizaciones.
        for modulo in ("lector", "finanzas", "formularios"):
            reloj_fijo = patch(modulo + ".hoy", return_value=date(2026, 10, 21))
            reloj_fijo.start()
            self.addCleanup(reloj_fijo.stop)

    def deuda(self, nombre):
        return next(f for f in self.n.dbs["db-deu"] if f["Deuda"] == nombre)

    def test_texto_libre_anota_las_cuotas_y_sube_la_deuda(self):
        t = self.di("300 sofa falabella credito 6 cuotas")
        self.assertIn("creé la deuda Banco Falabella. Ahora debes S/ 300.00", t)
        self.assertIn("En 6 cuotas de S/ 50.00, la primera en noviembre", t)
        self.assertEqual((self.movs[0]["Cuotas"], self.movs[0]["Tarjeta"]), (6, "Crédito"))

    def test_sin_escribir_credito_las_cuotas_ya_lo_dicen(self):
        self.di("300 sofa falabella 6 cuotas")
        self.assertEqual(self.movs[0]["Tarjeta"], "Crédito")

    def test_la_cuota_de_la_tarjeta_sale_de_las_compras(self):
        self.di("600 tv falabella credito 12 cuotas")       # 50 al mes
        self.di("300 sofa falabella credito 6 cuotas")      # 50 al mes
        self.di("45 almuerzo falabella credito")            # sin cuotas: no suma
        t = self.di("/deudas")
        self.assertIn("cuota S/ 100.00", t)
        self.assertIn("Tv · 12 cuotas desde noviembre · S/ 50.00 al mes", t)
        self.assertIn("Sofa · 6 cuotas desde noviembre · S/ 50.00 al mes", t)
        self.assertIn("Cuotas al mes: S/ 100.00", t)
        d = next(x for x in F.deudas(self.n, BASES) if x["deuda"] == "Banco Falabella")
        self.assertEqual(d["cuota"], 100)

    def test_la_cuota_baja_sola_cuando_la_compra_termina(self):
        self.di("300 sofa falabella credito 6 cuotas")
        d = F.hoy()
        def cuotas(fecha):
            return [(c["descripcion"], c["toca"], c["faltan"]) for c in F.compras_en_cuotas(self.n, BASES, fecha)]
        self.assertEqual(cuotas(d), [("Sofa", 0, 6)])                      # la primera cae el mes que viene
        self.assertEqual(cuotas(F.primer_mes_de_cuota(d)), [("Sofa", 1, 6)])
        self.assertEqual(cuotas(date(d.year if d.month < 7 else d.year + 1,
                                     d.month + 6 if d.month < 7 else d.month - 6, 1)), [("Sofa", 6, 1)])
        self.assertEqual(cuotas(date(d.year + 1, d.month, 1)), [])         # ya se terminó de pagar

    def test_no_pisa_la_cuota_que_el_usuario_puso_a_mano(self):
        self.di("/deuda Préstamo SIP 16224")
        self.deuda("Préstamo SIP")["Cuota mensual"] = 1500
        self.di("300 sofa falabella credito 6 cuotas")
        lista = {x["deuda"]: x["cuota"] for x in F.deudas(self.n, BASES)}
        self.assertEqual((lista["Préstamo SIP"], lista["Banco Falabella"]), (1500, 50))

    def test_la_columna_de_notion_no_se_toca(self):
        """La cuota calculada no se guarda: Cuota mensual sigue siendo del usuario."""
        self.di("300 sofa falabella credito 6 cuotas")
        self.di("/deudas")
        self.assertIsNone(self.deuda("Banco Falabella").get("Cuota mensual"))

    def test_el_formulario_pregunta_las_cuotas_solo_a_credito(self):
        self.di("/gasto")
        for b in ("Hoy", "Falabella", "Crédito"):
            self.toca(b)
        self.assertIn("¿En cuántas cuotas?", self.tg.ultimo)
        self.toca("6 cuotas")
        for b in ("Supermercado", "PEN", "Omitir"):
            self.toca(b)
        self.di("300")
        t = self.toca("Guardar")
        self.assertIn("En 6 cuotas de S/ 50.00", t)
        self.assertEqual(self.movs[0]["Cuotas"], 6)

    def test_a_debito_no_pregunta_cuotas(self):
        self.di("/gasto")
        for b in ("Hoy", "Falabella", "Débito"):
            self.toca(b)
        self.assertNotIn("cuántas cuotas", self.tg.ultimo)

    def test_borrar_la_compra_baja_la_cuota(self):
        self.di("300 sofa falabella credito 6 cuotas")
        self.assertIn("cuota S/ 50.00", self.di("/deudas"))
        self.di("/deshacer")
        t = self.di("/deudas")
        self.assertEqual(self.deuda("Banco Falabella")["Saldo"], 0)
        self.assertNotIn("cuota S/", t)

    def test_el_plan_de_deudas_usa_la_cuota_de_las_cuotas(self):
        self.di("1200 tv falabella credito 12 cuotas")       # 100 al mes, 12 meses
        t = self.di("/plan")
        self.assertIn("Solo con las cuotas (S/ 100.00 al mes)", t)


class Buscar(Base):
    def test_encuentra_por_descripcion_y_suma(self):
        self.di("45 pastillas farmacia")
        self.di("30 vitaminas farmacia")
        self.di("20 taxi")
        t = self.di("/buscar farmacia")
        self.assertIn("S/ 75.00", t)
        self.assertIn("en 2 gastos", t)
        self.assertIn("S/ 37.50 cada uno", t)
        self.assertIn("Pastillas", t)
        self.assertNotIn("Taxi", t)

    def test_busca_sin_tildes_ni_mayusculas_y_pide_todas_las_palabras(self):
        self.di("60 Cafe con Ana")
        self.di("25 cafe solo")
        self.assertIn("en 2 gastos", self.di("/buscar CAFÉ"))
        t = self.di("/buscar cafe ana")
        self.assertIn("en 1 gasto", t)
        self.assertNotIn("cada uno", t)

    def test_busca_por_categoria_y_medio_de_pago(self):
        self.di("45 almuerzo interbank")
        self.assertIn("Almuerzo", self.di("/buscar interbank"))
        self.assertIn("Almuerzo", self.di("/buscar restaurantes"))

    def test_separa_ingresos_de_gastos(self):
        self.di("+1500 pago de facebook")
        self.di("20 comision facebook")
        t = self.di("/buscar facebook")
        self.assertIn("S/ 20.00", t)
        self.assertIn("en 1 gasto", t)
        self.assertIn("S/ 1,500.00 en 1 de ingreso", t)

    def test_limita_el_periodo(self):
        self.di("45 almuerzo 15/08")
        self.di("30 cena")
        self.assertIn("en 2 gastos", self.di("/buscar a"))     # las dos tienen "a"
        self.assertIn("en 1 gasto", self.di("/buscar a mes"))
        self.assertIn("en 2 gastos", self.di("/buscar a año"))

    def test_sin_resultados_y_sin_palabras(self):
        self.di("45 almuerzo")
        self.assertIn("No encontré nada", self.di("/buscar helicoptero"))
        self.assertIn("Escribe qué buscar", self.di("/buscar"))
        self.assertIn("Falta qué buscar", self.di("/buscar mes"))


class Comparar(Base):
    def anteayer_del_mes_pasado(self, texto):
        """Anota algo con fecha del mes pasado, el mismo dia de hoy (o el ultimo que exista)."""
        d = F.hoy()
        pasado = F.mes(d.replace(day=1) - timedelta(days=1))
        dia = min(d.day, pasado.hasta.day)
        return self.di("%s %s/%s" % (texto, dia, pasado.desde.month))

    def test_compara_totales_y_categorias(self):
        self.anteayer_del_mes_pasado("200 supermercado")
        self.anteayer_del_mes_pasado("100 taxi")
        self.di("300 supermercado")
        t = self.di("/comparar")
        self.assertIn("Gastos: <b>S/ 300.00</b>", t)
        self.assertIn("Supermercado · <b>S/ 300.00</b>", t)
        self.assertIn("↑ 50%", t)
        self.assertIn("antes S/ 100.00, este mes nada", t)   # el taxi desaparecio
        self.assertIn("Lo que más subió es supermercado: S/ 100.00 más", t)

    def test_marca_lo_nuevo_del_mes(self):
        self.anteayer_del_mes_pasado("200 supermercado")
        self.di("120 dentista")
        self.assertIn("nuevo este mes", self.di("/comparar"))

    def test_corta_los_dos_meses_el_mismo_dia(self):
        """El mes pasado se corta hoy mismo: si no, 8 dias contra 30 diria cualquier cosa."""
        d = F.hoy()
        pasado = F.mes(d.replace(day=1) - timedelta(days=1))
        self.anteayer_del_mes_pasado("200 supermercado")
        self.di("50 supermercado %d/%d" % (pasado.hasta.day, pasado.desde.month))   # fin del mes pasado
        t = self.di("/comparar")
        if d.day < pasado.hasta.day:
            self.assertIn("hasta el día %d" % d.day, t)
            self.assertIn("antes S/ 200.00", t)            # los 50 del fin de mes quedan fuera
            self.assertNotIn("antes S/ 250.00", t)
        else:
            # Hoy es el ultimo dia del mes pasado o mas: la ventana lo cubre entero, asi que los
            # 50 del fin de mes SI entran. Antes esto estaba afuera del if y el test fallaba todos
            # los fines de mes, aunque el calculo estuviera bien.
            self.assertIn("antes S/ 250.00", t)

    def test_sin_nada_no_explota(self):
        self.assertIn("Todavía no hay movimientos", self.di("/comparar"))

    def test_el_boton_del_menu_funciona(self):
        self.di("45 almuerzo")
        self.di("/start")
        self.assertIn("contra", self.toca("Comparar"))


class FechaDeCorte(Base):
    """El día que cierra el estado de cuenta decide en qué mes se paga lo que compras."""

    def deuda(self, nombre):
        return next(f for f in self.n.dbs["db-deu"] if f["Deuda"] == nombre)

    def test_corte_se_guarda_y_se_ve_en_deudas(self):
        self.di("/deuda Banco Falabella 1200")
        self.deuda("Banco Falabella")["Día de pago"] = 30
        t = self.di("/corte Falabella 10")
        self.assertIn("cierra el día 10 de cada mes", t)
        self.assertEqual(self.deuda("Banco Falabella")["Día de corte"], 10)
        self.assertIn("cierra el día 10 · paga el día 30", self.di("/deudas"))

    def test_sin_corte_lo_pide(self):
        self.di("250 ropa falabella credito")
        self.assertIn("/corte Falabella 10", self.di("/deudas"))

    def test_al_comprar_dice_en_que_estado_de_cuenta_cae(self):
        self.di("/deuda Banco Falabella 0")
        self.deuda("Banco Falabella")["Día de pago"] = 30
        self.di("/corte Falabella 28")
        t = self.di("250 ropa falabella credito")
        self.assertIn("estado de cuenta que cierra el 28/", t)
        self.assertIn("se paga el 30/", t)

    def test_errores_de_escritura(self):
        self.assertIn("Escribe la tarjeta y el día", self.di("/corte"))
        self.assertIn("Escribe la tarjeta y el día", self.di("/corte Falabella"))
        self.assertIn("entre 1 y 31", self.di("/corte Falabella 45"))
        self.assertIn("No encuentro la deuda", self.di("/corte Scotiabank 10"))


class FormularioSobreviveAlReinicio(Base):
    """El servidor reinicia el bot cada vez que baja cambios de GitHub. Un formulario a medio
    llenar no se puede perder: antes la pregunta quedaba en pantalla sin botones y trabada."""

    def reiniciar(self):
        self.bot = Bot(self.tg, self.n, BASES, {YO})

    def test_sigue_donde_iba_despues_de_reiniciar(self):
        self.di("/gasto")
        self.assertIn("¿Qué fecha?", self.tg.ultimo)
        guardado = self.tg.data_de("Hoy")
        self.reiniciar()
        self.bot.procesar(boton(guardado))
        self.assertIn("¿De qué cuenta sale?", self.tg.ultimo)   # avanzó, no se perdió
        self.toca("Interbank")
        self.toca("Débito")
        for b in ("Supermercado", "PEN", "Omitir"):
            self.toca(b)
        self.di("250")
        self.toca("Guardar")
        f = self.movs[0]
        self.assertEqual((f["Cuenta"], f["Medio de pago"], f["Monto"]), ("Gastos", "Interbank", 250))

    def test_aguanta_varios_reinicios_y_el_texto_escrito(self):
        self.di("/gasto")
        self.reiniciar()
        self.di("15/09")                      # la fecha escrita, no tocada
        self.reiniciar()
        self.toca("Efectivo")
        self.reiniciar()
        for b in ("Supermercado", "PEN", "Omitir"):
            self.toca(b)
        self.di("80")
        self.reiniciar()
        self.toca("Guardar")
        self.assertEqual(self.movs[0]["Fecha"][5:], "09-15")

    def test_un_formulario_de_otro_dia_no_revive(self):
        self.di("/gasto")
        datos = json.loads(formularios.ESTADOS.read_text())
        datos[str(YO)]["dia"] = "2020-01-01"
        formularios.ESTADOS.write_text(json.dumps(datos))
        self.reiniciar()
        self.assertFalse(self.bot.form.activo(YO))
        self.assertIn("45.00", self.di("45 almuerzo"))     # el texto se anota, no va al formulario

    def test_un_archivo_roto_no_deja_al_bot_sin_arrancar(self):
        formularios.ESTADOS.write_text("{no es json")
        self.reiniciar()
        self.assertFalse(self.bot.form.activo(YO))
        self.assertIn("¿Qué fecha?", self.di("/gasto"))

    def test_si_de_todas_formas_se_perdio_ofrece_empezar_de_nuevo(self):
        self.di("/gasto")
        guardado = self.tg.data_de("Hoy")
        self.di("/cancelar")                  # ya no hay formulario
        self.bot.procesar(boton(guardado))
        self.assertIn("Empezamos de nuevo", self.tg.ultimo)
        self.assertIn("➖ Gasto", [t for t, _ in self.tg.botones()])
        self.assertIn("¿Qué fecha?", self.toca("➖ Gasto"))


class RelojPorBotones(Base):
    """/reloj da botones de tope; se toca uno y el bot pregunta qué vas a hacer.

    Lo más importante de acá: mientras el bot espera el nombre de la tarea, lo que escribas NO
    puede terminar anotado como un gasto.
    """

    def test_mis_tiempos_elige_actividad_y_duracion(self):
        self.di("/reloj")
        self.toca("📊 Mis tiempos")
        self.toca("Facebook")
        texto = self.toca("⏱ 2 horas")
        self.assertIn("Facebook", texto)
        self.assertIn("2 h 00 min", texto)
        self.assertIn("cada 30 minutos", texto)
        self.assertIn("Facebook", self.toca("⏱ Ver cronómetro"))
        self.assertEqual(self.movs, [])

    def test_mis_tiempos_duracion_personalizada(self):
        self.di("/reloj")
        self.toca("📊 Mis tiempos")
        self.toca("Routenote")
        self.toca("✏️ Otro")
        self.assertIn("arrancando", self.di("90"))
        self.assertIn("Routenote", self.toca("⏹ Terminar"))
        self.assertEqual(self.movs, [])

    def test_bloques_por_actividad_no_registran_gastos(self):
        for nombre in ("Facebook", "Freshtunes", "Routenote", "Criptomonedas", "Páginas web", "Otros"):
            self.di("/reloj")
            self.toca("⏱ 30 min")
            self.assertIn("arrancando", self.toca(nombre))
            self.toca("⏹ Terminar")
            self.assertEqual(reloj.historial(nombre)["veces"], 1)
        self.assertEqual(self.movs, [])

    def test_bloques_con_duracion_personalizada(self):
        self.di("/reloj")
        self.toca("✏️ Otro")
        self.di("90")
        self.assertIn("arrancando", self.toca("Facebook"))
        self.assertEqual(self.movs, [])

    def test_ofrece_los_topes(self):
        self.di("/reloj")
        etiquetas = [t for t, _ in self.tg.botones()]
        for b in ("⏱ 30 min", "⏱ 1 hora", "⏱ 3 horas", "♾ Sin tope", "📊 Mis tiempos"):
            self.assertIn(b, etiquetas)

    def test_tocar_un_tope_pregunta_que_vas_a_hacer(self):
        self.di("/reloj")
        t = self.toca("⏱ 1 hora")
        self.assertIn("¿Qué vas a hacer?", t)
        self.assertIn("1 h 00 min", t)

    def test_el_nombre_arranca_el_bloque_y_no_se_anota_como_gasto(self):
        self.di("/reloj")
        self.toca("⏱ 1 hora")
        t = self.di("publicaciones facebook")
        self.assertIn("publicaciones facebook", t)
        self.assertIn("arrancando", t)
        self.assertEqual(self.movs, [])

    def test_sin_tope_no_promete_aviso(self):
        self.di("/reloj")
        self.assertIn("sin aviso", self.toca("♾ Sin tope"))

    def test_cancelar_no_arranca_nada(self):
        self.di("/reloj")
        self.toca("⏱ 1 hora")
        self.toca("✖️ Cancelar")
        self.assertIn("Reloj de trabajo", self.di("/reloj"))   # vuelve a ofrecer los topes

    def test_con_algo_corriendo_ofrece_terminar(self):
        self.di("/reloj")
        self.toca("⏱ 30 min")
        self.di("facebook")
        self.di("/reloj")
        self.assertIn("⏹ Terminar", [t for t, _ in self.tg.botones()])

    def test_terminar_por_boton_guarda_el_bloque(self):
        self.di("/reloj")
        self.toca("⏱ 30 min")
        self.di("facebook")
        self.assertIn("facebook", self.toca("⏹ Terminar"))
        self.assertEqual(reloj.historial("facebook")["veces"], 1)

    def test_despues_de_cerrar_el_texto_vuelve_a_ser_un_gasto(self):
        self.di("/reloj")
        self.toca("⏱ 30 min")
        self.di("facebook")
        self.toca("⏹ Terminar")
        self.di("45 almuerzo")
        self.assertEqual(len(self.movs), 1)

    def test_el_reloj_esta_en_el_menu_de_start(self):
        """Si no está en los botones de /start, para el usuario no existe."""
        self.di("/start")
        self.assertIn("⏱ Reloj", [t for t, _ in self.tg.botones()])
        self.assertIn("Reloj de trabajo", self.toca("⏱ Reloj"))

    def test_hay_opciones_de_varias_horas(self):
        self.di("/reloj")
        etiquetas = [t for t, _ in self.tg.botones()]
        for b in ("⏱ 15 min", "⏱ 45 min", "⏱ 2 horas", "⏱ 4 horas", "⏱ 6 horas", "⏱ 8 horas", "✏️ Otro"):
            self.assertIn(b, etiquetas)

    def test_otro_pide_el_tiempo_y_despues_el_nombre(self):
        self.di("/reloj")
        self.assertIn("¿Cuánto tiempo?", self.toca("✏️ Otro"))
        t = self.di("2 horas")
        self.assertIn("2 h 00 min", t)
        self.assertIn("¿Y qué vas a hacer?", t)
        t = self.di("editar video")
        self.assertIn("editar video", t)
        self.assertIn("arrancando", t)
        self.assertEqual(self.movs, [])          # nada se anotó como gasto

    def test_otro_con_un_tiempo_que_no_se_entiende_vuelve_a_pedirlo(self):
        self.di("/reloj")
        self.toca("✏️ Otro")
        self.assertIn("Escribe solo cuánto tiempo", self.di("cualquier cosa"))
        self.assertEqual(self.movs, [])
        self.assertIn("2 h 00 min", self.di("120"))   # sigue esperando, no se perdió el paso


class VencimientoPorTelegram(Base):
    def test_guarda_servicio_y_confirma(self):
        texto = self.di('/vencimiento Internet 15')
        self.assertIn('tres días antes', texto)
        self.assertEqual(self.n.dbs['db-rec'][0]['Día'], 15)

    def test_rechaza_dia_invalido(self):
        self.di('/vencimiento Luz 32')
        self.assertEqual(self.n.dbs['db-rec'], [])


class PendientesPorTelegram(Base):
    def test_botones_guardan_tarea_sin_registrarla_como_gasto(self):
        self.di('/pendientes')
        self.toca('Agregar tareas')
        self.di('Comprar 20 cuadernos')
        self.toca('Mañana')
        self.assertEqual(len(pendientes.lista(YO)), 1)
        self.assertEqual(self.movs, [])

    def test_otro_comando_cancela_captura_de_tareas(self):
        self.di('/pendientes')
        self.toca('Agregar tareas')
        self.di('/cancelar')
        self.assertFalse(pendientes.esperando(YO))
