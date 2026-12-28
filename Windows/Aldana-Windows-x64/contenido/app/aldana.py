from pathlib import Path
from datetime import datetime
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk
from procesador import procesar_archivo, ENCABEZADO_DIRECCION

# Paleta cálida (vino y crema) del rediseño
CABECERA_INICIO = "#6F2830"
CABECERA_FIN = "#8B3A43"
FONDO = "#F5F1E8"
TARJETA = "#FCF9F2"
BORDE = "#E2D9CA"
BORDE_CAMPO = "#D9CFBF"
TEXTO = "#2E2A26"
TENUE = "#6B6257"
VINO = "#7C2F37"
VINO_HOVER = "#6A2730"
VINO_PRESIONADO = "#592028"
VINO_CLARO = "#F0E2DD"
ADVERTENCIA = "#A05A1C"
ERROR = "#B3261E"
EXITO = "#3E6B4F"
FUENTE = "Arial"


def _mezclar(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _elegir_fuente(raiz, candidatas, defecto):
    familias = set(tkfont.families(raiz))
    return next((f for f in candidatas if f in familias), defecto)


def _saludo_aldana(hora=None):
    hora = datetime.now().hour if hora is None else hora
    if 5 <= hora < 13:
        return "Buenos días, Aldana"
    if 13 <= hora < 21:
        return "Buenas tardes, Aldana"
    return "Buenas noches, Aldana"


def _poligono_redondeado(lienzo, x1, y1, x2, y2, radio, **opciones):
    radio = min(radio, (x2 - x1) / 2, (y2 - y1) / 2)
    puntos = [x1 + radio, y1, x2 - radio, y1, x2, y1, x2, y1 + radio,
              x2, y2 - radio, x2, y2, x2 - radio, y2, x1 + radio, y2,
              x1, y2, x1, y2 - radio, x1, y1 + radio, x1, y1]
    return lienzo.create_polygon(puntos, smooth=True, splinesteps=36, **opciones)


class PanelRedondeado(tk.Canvas):
    """Contenedor con esquinas redondeadas que aloja un tk.Frame interior."""

    def __init__(self, padre, *, expandir=False, radio=10, px=18, py=12,
                 relleno=TARJETA, borde=BORDE, fondo_exterior=FONDO, empaquetar=None):
        super().__init__(padre, bg=fondo_exterior, highlightthickness=0, bd=0,
                         height=180 if expandir else 40)
        self._expandir = expandir
        self._radio, self._px, self._py = radio, px, py
        self._relleno, self._borde = relleno, borde
        self._tamano = None
        self.cuerpo = tk.Frame(self, bg=relleno)
        self._ventana = self.create_window(px, py, window=self.cuerpo, anchor="nw")
        if empaquetar:
            self.pack(**empaquetar)
        self.cuerpo.bind("<Configure>", self._ajustar)
        self.bind("<Configure>", self._redibujar)

    def _ajustar(self, _=None):
        if self._expandir:
            return
        alto = self.cuerpo.winfo_reqheight() + 2 * self._py
        if alto > 1 and int(float(super().cget("height"))) != alto:
            super().configure(height=alto)

    def _redibujar(self, _=None):
        ancho, alto = self.winfo_width(), self.winfo_height()
        if ancho <= 1 or alto <= 1 or self._tamano == (ancho, alto):
            return
        self._tamano = (ancho, alto)
        self.delete("forma")
        _poligono_redondeado(self, 1, 1, ancho - 1, alto - 1, self._radio,
                             fill=self._relleno, outline=self._borde, width=1, tags="forma")
        self.coords(self._ventana, self._px, self._py)
        self.itemconfigure(self._ventana, width=max(1, ancho - 2 * self._px))
        if self._expandir:
            self.itemconfigure(self._ventana, height=max(1, alto - 2 * self._py))
        self.tag_lower("forma")


class Boton(tk.Canvas):
    """Botón redondeado dibujado en canvas; admite estado normal/disabled."""

    ESTILOS = {
        "primario": dict(fondo=VINO, hover=VINO_HOVER, presionado=VINO_PRESIONADO, borde=VINO,
                         texto="#FFFFFF", texto_deshabilitado="#F7EFEA",
                         fondo_deshabilitado="#C9B3AF", borde_deshabilitado="#C9B3AF",
                         altura=40, padx=20, fuente=11, negrita=True),
        "secundario": dict(fondo="#F3EDE2", hover="#ECE4D5", presionado="#E1D7C5", borde=BORDE_CAMPO,
                           texto=TEXTO, texto_deshabilitado="#B9AE9F",
                           fondo_deshabilitado="#F5F0E7", borde_deshabilitado="#E8E0D4",
                           altura=38, padx=16, fuente=11, negrita=False),
        "fantasma": dict(fondo=TARJETA, hover="#F2EADD", presionado="#E9DFCE", borde=TARJETA,
                         texto=TENUE, texto_deshabilitado="#C4B9AA",
                         fondo_deshabilitado=TARJETA, borde_deshabilitado=TARJETA,
                         altura=28, padx=8, fuente=10, negrita=False),
    }

    def __init__(self, padre, texto, command=None, estilo="secundario", icono=None,
                 icono_derecha=False, fondo_exterior=TARJETA):
        self._estilo = self.ESTILOS[estilo]
        self._estilo_nombre = estilo
        self._texto = texto
        self._command = command
        self._icono = icono
        self._icono_derecha = icono_derecha
        self._estado = "normal"
        self._encima = self._presionado = self._enfocado = False
        self._fuente = ((FUENTE, self._estilo["fuente"], "bold") if self._estilo["negrita"]
                        else (FUENTE, self._estilo["fuente"]))
        ancho_texto = tkfont.Font(font=self._fuente).measure(texto)
        separacion = 8 if icono else 0
        ancho = self._estilo["padx"] * 2 + ancho_texto + self._ancho_icono() + separacion
        super().__init__(padre, width=ancho, height=self._estilo["altura"], bg=fondo_exterior,
                         highlightthickness=0, bd=0, takefocus=1)
        self.bind("<Enter>", self._entrar)
        self.bind("<Leave>", self._salir)
        self.bind("<ButtonPress-1>", self._apretar)
        self.bind("<ButtonRelease-1>", self._soltar)
        self.bind("<FocusIn>", self._enfocar)
        self.bind("<FocusOut>", self._desenfocar)
        self.bind("<Return>", self._activar)
        self.bind("<space>", self._activar)
        self._dibujar()

    # Compatibilidad con configure(state=...) / cget("state") usados por la app
    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
            cnf = None
        if "state" in kw:
            self._estado = kw.pop("state")
            self._dibujar()
        if cnf is not None:
            return super().configure(cnf, **kw)
        if kw:
            return super().configure(**kw)
        return None

    config = configure

    def cget(self, clave):
        if clave == "state":
            return self._estado
        return super().cget(clave)

    def invoke(self):
        if self._estado == "normal" and self._command:
            self._command()

    def _ancho_icono(self):
        return {"reproducir": 11, "basura": 12, "archivo": 10, "guardar": 12}.get(self._icono, 0)

    def _colores(self):
        e = self._estilo
        if self._estado == "disabled":
            return e["fondo_deshabilitado"], e["borde_deshabilitado"], e["texto_deshabilitado"]
        fondo = e["fondo"]
        if self._encima:
            fondo = e["presionado"] if self._presionado else e["hover"]
        borde = fondo if e["borde"] == e["fondo"] else e["borde"]
        return fondo, borde, e["texto"]

    def _dibujar(self):
        self.delete("all")
        ancho = int(float(self.cget("width")))
        alto = int(float(self.cget("height")))
        fondo, borde, color_texto = self._colores()
        _poligono_redondeado(self, 0, 0, ancho - 1, alto - 1, 8, fill=fondo, outline=borde, width=1)
        if self._enfocado and self._estado == "normal":
            aro = "#F1D6D3" if self._estilo_nombre == "primario" else VINO
            _poligono_redondeado(self, 3, 3, ancho - 4, alto - 4, 6, fill="", outline=aro, width=1)
        fuente = tkfont.Font(font=self._fuente)
        ancho_texto = fuente.measure(self._texto)
        ancho_icono = self._ancho_icono()
        separacion = 8 if self._icono else 0
        total = ancho_texto + ancho_icono + separacion
        x = (ancho - total) / 2
        y = alto / 2
        if self._icono and not self._icono_derecha:
            self._dibujar_icono(x, y, color_texto)
            x += ancho_icono + separacion
        self.create_text(x, y, text=self._texto, anchor="w", fill=color_texto, font=self._fuente)
        if self._icono and self._icono_derecha:
            x += ancho_texto + separacion
            self._dibujar_icono(x, y, color_texto)

    def _dibujar_icono(self, x, cy, color):
        if self._icono == "reproducir":
            self.create_polygon(x + 1, cy - 5, x + 11, cy, x + 1, cy + 5, fill=color, outline=color)
        elif self._icono == "basura":
            self.create_line(x, cy - 4, x + 12, cy - 4, fill=color, width=1.4)
            self.create_line(x + 4, cy - 6.5, x + 8, cy - 6.5, fill=color, width=1.4)
            self.create_line(x + 2, cy - 4, x + 2.8, cy + 6, fill=color, width=1.4)
            self.create_line(x + 10, cy - 4, x + 9.2, cy + 6, fill=color, width=1.4)
            self.create_line(x + 2.8, cy + 6, x + 9.2, cy + 6, fill=color, width=1.4)
            self.create_line(x + 5, cy - 1.5, x + 5, cy + 3.5, fill=color, width=1.2)
            self.create_line(x + 7, cy - 1.5, x + 7, cy + 3.5, fill=color, width=1.2)
        elif self._icono == "archivo":
            self.create_polygon(x + 1, cy - 6, x + 6, cy - 6, x + 9, cy - 3, x + 9, cy + 6, x + 1, cy + 6,
                                outline=color, fill="", width=1.3)
            self.create_line(x + 6, cy - 6, x + 6, cy - 3, x + 9, cy - 3, fill=color, width=1.2)
            self.create_line(x + 3, cy + 0.5, x + 7, cy + 0.5, fill=color, width=1.2)
            self.create_line(x + 3, cy + 3, x + 7, cy + 3, fill=color, width=1.2)
        elif self._icono == "guardar":
            self.create_line(x + 6, cy - 6, x + 6, cy + 1, fill=color, width=1.4)
            self.create_line(x + 2.5, cy - 2.5, x + 6, cy + 1, x + 9.5, cy - 2.5, fill=color, width=1.4)
            self.create_line(x + 1, cy + 2.5, x + 1, cy + 6, x + 11, cy + 6, x + 11, cy + 2.5,
                             fill=color, width=1.4)

    def _entrar(self, _):
        if self._estado == "normal":
            self._encima = True
            self._dibujar()

    def _salir(self, _):
        self._encima = False
        self._presionado = False
        if self._estado == "normal":
            self._dibujar()

    def _apretar(self, _):
        if self._estado != "normal":
            return
        self._presionado = True
        self.focus_set()
        self._dibujar()

    def _soltar(self, evento):
        if self._estado != "normal":
            return
        dentro = 0 <= evento.x <= self.winfo_width() and 0 <= evento.y <= self.winfo_height()
        estaba = self._presionado
        self._presionado = False
        self._dibujar()
        if estaba and dentro and self._command:
            self._command()

    def _enfocar(self, _):
        self._enfocado = True
        self._dibujar()

    def _desenfocar(self, _):
        self._enfocado = False
        self._dibujar()

    def _activar(self, _):
        self.invoke()
        return "break"


class Cabecera(tk.Canvas):
    ALTO = 76
    BTN_ALTO = 36

    def __init__(self, padre, command=None):
        super().__init__(padre, height=self.ALTO, highlightthickness=0, bd=0, bg=CABECERA_INICIO)
        self.pack(fill="x")
        self._refresco = None
        self._command = command
        self._btn = None
        self._btn_encima = self._btn_presionado = self._btn_enfoque = False
        self.bind("<Configure>", self._dibujar)
        self.bind("<Destroy>", self._cancelar_refresco)
        if command is not None:
            self.configure(takefocus=1)
            self.bind("<Motion>", self._mover)
            self.bind("<Leave>", self._salir)
            self.bind("<ButtonPress-1>", self._apretar)
            self.bind("<ButtonRelease-1>", self._soltar)
            self.bind("<FocusIn>", self._enfocar)
            self.bind("<FocusOut>", self._desenfocar)
            self.bind("<Return>", self._activar)
            self.bind("<space>", self._activar)
        self._programar_refresco()

    def _programar_refresco(self):
        self._refresco = self.after(30000, self._refrescar)

    def _refrescar(self):
        self._refresco = None
        self._dibujar()
        self._programar_refresco()

    def _cancelar_refresco(self, evento):
        if evento.widget is self and self._refresco is not None:
            self.after_cancel(self._refresco)
            self._refresco = None

    def _colores_boton(self):
        if self._btn_presionado:
            return "#E6D2BF", "#E0C9B4"
        if self._btn_encima:
            return "#F4E7D9", "#EAD8C7"
        return "#FBF2E7", "#EAD9C9"

    def _dibujar(self, _=None):
        ancho = max(self.winfo_width(), 1)
        alto = self.ALTO
        self.delete("todo")
        for y in range(alto):
            color = _mezclar(CABECERA_INICIO, CABECERA_FIN, y / max(1, alto - 1))
            self.create_line(0, y, ancho, y, fill=color, tags="todo")
        self.create_text(28, 19, text=_saludo_aldana(), anchor="nw", fill="#FFFFFF",
                         font=(FUENTE, 26, "bold"), tags="todo")
        if self._command is None:
            self._btn = None
            return
        fuente = (FUENTE, 11, "bold")
        ancho_texto = tkfont.Font(font=fuente).measure("Informar error")
        ancho_btn = ancho_texto + 32
        x2, y2 = ancho - 28, (alto + self.BTN_ALTO) // 2
        x1, y1 = x2 - ancho_btn, y2 - self.BTN_ALTO
        self._btn = (x1, y1, x2, y2)
        fondo, borde = self._colores_boton()
        _poligono_redondeado(self, x1, y1, x2, y2, 8, fill=fondo, outline=borde, width=1, tags="todo")
        if self._btn_enfoque:
            _poligono_redondeado(self, x1 + 3, y1 + 3, x2 - 3, y2 - 3, 6,
                                 fill="", outline="#F1D6D3", width=1, tags="todo")
        self.create_text((x1 + x2) / 2, (y1 + y2) / 2, text="Informar error", fill=VINO,
                         font=fuente, tags="todo")

    def invoke(self):
        if self._command is not None:
            self._command()

    def _dentro_boton(self, x, y):
        if self._btn is None:
            return False
        x1, y1, x2, y2 = self._btn
        return x1 <= x <= x2 and y1 <= y <= y2

    def _mover(self, evento):
        encima = self._dentro_boton(evento.x, evento.y)
        self.configure(cursor="" if encima else "arrow")
        if encima != self._btn_encima:
            self._btn_encima = encima
            if not encima:
                self._btn_presionado = False
            self._dibujar()

    def _salir(self, _):
        if self._btn_encima or self._btn_presionado:
            self._btn_encima = self._btn_presionado = False
            self.configure(cursor="arrow")
            self._dibujar()

    def _apretar(self, evento):
        if self._dentro_boton(evento.x, evento.y):
            self._btn_presionado = True
            self.focus_set()
            self._dibujar()

    def _soltar(self, evento):
        estaba = self._btn_presionado
        self._btn_presionado = False
        self._dibujar()
        if estaba and self._dentro_boton(evento.x, evento.y):
            self._command()

    def _enfocar(self, _):
        self._btn_enfoque = True
        self._dibujar()

    def _desenfocar(self, _):
        self._btn_enfoque = False
        self._dibujar()

    def _activar(self, _):
        self.invoke()
        return "break"


class DialogoInforme(tk.Toplevel):
    """Ventana para escribir un informe de error y guardarlo como JSON."""

    def __init__(self, padre):
        super().__init__(padre)
        self._padre = padre
        self.title("Informar error")
        self.configure(bg=FONDO)
        self.transient(padre)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _: self.destroy())

        contenedor = tk.Frame(self, bg=FONDO, padx=22, pady=18)
        contenedor.pack(fill="both", expand=True)
        tk.Label(contenedor, text="Informar error", bg=FONDO, fg=TEXTO,
                 font=(FUENTE, 15, "bold")).pack(anchor="w")
        tk.Label(contenedor, text="Escribí el detalle del error. Al enviar se guarda un archivo .json solo con este informe.",
                 bg=FONDO, fg=TENUE, font=(FUENTE, 10)).pack(anchor="w", pady=(4, 10))

        panel = PanelRedondeado(contenedor, radio=8, px=8, py=6, fondo_exterior=FONDO,
                                relleno="#FDFBF6", borde=BORDE_CAMPO)
        panel.pack(fill="both", expand=True)
        self.texto = tk.Text(panel.cuerpo, height=10, wrap="word", bg="#FDFBF6", fg=TEXTO,
                             relief="flat", bd=0, font=(FUENTE, 11), padx=8, pady=6,
                             insertbackground=TEXTO, highlightthickness=0, undo=True)
        self.texto.pack(side="left", fill="both", expand=True)
        barra_texto = ttk.Scrollbar(panel.cuerpo, orient="vertical", command=self.texto.yview)
        barra_texto.pack(side="right", fill="y")
        self.texto.configure(yscrollcommand=barra_texto.set)

        botones = tk.Frame(contenedor, bg=FONDO)
        botones.pack(fill="x", pady=(12, 0))
        self.btn_enviar = Boton(botones, "Enviar", estilo="primario",
                                command=self.enviar, fondo_exterior=FONDO)
        self.btn_enviar.pack(side="right")
        self.btn_cancelar = Boton(botones, "Cancelar", estilo="secundario",
                                  command=self.destroy, fondo_exterior=FONDO)
        self.btn_cancelar.pack(side="right", padx=(0, 10))

        self.update_idletasks()
        ancho, alto = 560, 380
        x = padre.winfo_rootx() + max(0, (padre.winfo_width() - ancho) // 2)
        y = padre.winfo_rooty() + max(0, (padre.winfo_height() - alto) // 3)
        self.geometry(f"{ancho}x{alto}+{x}+{y}")
        self.minsize(460, 320)
        self.grab_set()
        self.after(50, self.texto.focus_set)

    def enviar(self):
        texto = self.texto.get("1.0", "end-1c").strip()
        if not texto:
            messagebox.showinfo("Falta el informe", "Escribí el detalle del error antes de enviar.",
                                parent=self)
            self.texto.focus_set()
            return
        ruta = filedialog.asksaveasfilename(
            parent=self,
            title="Guardar informe de error",
            defaultextension=".json",
            initialdir=self._padre._ultima_carpeta,
            initialfile="informe_error.json",
            filetypes=[("Informe JSON", "*.json")],
        )
        if not ruta:
            return
        destino = Path(ruta).expanduser()
        if destino.suffix.lower() != ".json":
            destino = destino.with_suffix(".json")
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            with destino.open("w", encoding="utf-8") as archivo:
                json.dump({"informe": texto}, archivo, ensure_ascii=False, indent=2)
                archivo.write("\n")
        except OSError as exc:
            messagebox.showerror("No se pudo guardar", str(exc), parent=self)
            return
        self._padre._ultima_carpeta = str(destino.parent)
        self._padre._poner_estado(f"✓ Informe guardado: {destino}", VINO)
        self.destroy()


class Aplicacion(tk.Tk):
    def __init__(self):
        super().__init__()
        global FUENTE
        FUENTE = _elegir_fuente(self, ("Segoe UI", "Helvetica Neue", "Arial"), "Arial")
        self.title("Aldana · Dirección General y cantidad de horas")
        self.configure(bg=FONDO)
        self.minsize(860, 680)
        self.archivos, self.eventos, self.ocupada = [], queue.Queue(), False
        self.ultimo_resultado = None
        self._enlaces_log = 0
        self._rutas_log = {}
        self._acciones_log = {}
        self._pendientes = []
        self._lote_ok = []
        self._carpeta_temporal = None
        descargas = Path.home() / "Downloads"
        self._ultima_carpeta = str(descargas if descargas.is_dir() else Path.home())
        self.encabezado = tk.StringVar(value=ENCABEZADO_DIRECCION)
        self.estado = tk.StringVar(value="Selecciona los archivos para comenzar.")
        self._configurar_estilos()
        self._construir_interfaz()
        self._centrar(980, 800)
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.after(100, self.recibir)

    # ------------------------------------------------------------------ estilos
    def _configurar_estilos(self):
        self.style = ttk.Style(self)
        if "clam" in self.style.theme_names():
            self.style.theme_use("clam")
        s = self.style
        s.configure("TFrame", background=FONDO)
        s.configure("Card.TLabel", background=TARJETA, foreground=TEXTO, font=(FUENTE, 11))
        s.configure("CardMuted.TLabel", background=TARJETA, foreground=TENUE, font=(FUENTE, 10))
        s.configure("CardTitle.TLabel", background=TARJETA, foreground=TEXTO, font=(FUENTE, 12, "bold"))
        s.configure("TEntry", fieldbackground="#FDFBF6", foreground=TEXTO,
                    bordercolor=BORDE_CAMPO, lightcolor=BORDE_CAMPO, darkcolor=BORDE_CAMPO,
                    padding=(10, 8))
        s.map("TEntry",
              bordercolor=[("focus", VINO)],
              lightcolor=[("focus", VINO)],
              darkcolor=[("focus", VINO)])
        s.configure("Accent.Horizontal.TProgressbar",
                    troughcolor="#E9E0D2", background=VINO,
                    bordercolor="#E9E0D2", lightcolor=VINO, darkcolor=VINO,
                    thickness=12)
        s.configure("Vertical.TScrollbar",
                    background="#D8CEC0", troughcolor=TARJETA,
                    bordercolor=TARJETA, lightcolor="#D8CEC0", darkcolor="#D8CEC0",
                    arrowcolor=TENUE, arrowsize=12)
        s.map("Vertical.TScrollbar", background=[("active", "#C5B8A6")])

    # --------------------------------------------------------------- estructura
    def _construir_interfaz(self):
        self.barra_superior = Cabecera(self, command=self.informar_error)
        marco = ttk.Frame(self, padding=(26, 16, 26, 12))
        marco.pack(fill="both", expand=True)

        self._tarjeta_archivos(marco)
        self._tarjeta_configuracion(marco)
        self._acciones(marco)
        self._registro(marco)

    def _tarjeta(self, padre, titulo, subtitulo=None, expandir=False):
        panel = PanelRedondeado(padre, expandir=expandir, radio=10, px=18, py=12,
                                empaquetar={"fill": "both" if expandir else "x",
                                            "expand": expandir, "pady": (0, 12)})
        encabezado = tk.Frame(panel.cuerpo, bg=TARJETA)
        encabezado.pack(fill="x", pady=(0, 8))
        ttk.Label(encabezado, text=titulo, style="CardTitle.TLabel").pack(side="left")
        if subtitulo:
            ttk.Label(encabezado, text=subtitulo, style="CardMuted.TLabel").pack(side="left", padx=(10, 0))
        return panel.cuerpo, encabezado

    def _tarjeta_archivos(self, padre):
        cuerpo, encabezado = self._tarjeta(padre, "Archivos de entrada")
        self.vaciar = Boton(encabezado, "Vaciar lista", estilo="fantasma", icono="basura",
                            icono_derecha=True, command=self.vaciar_lista)
        self.vaciar.configure(state="disabled")
        self.vaciar.pack(side="right")

        fila = tk.Frame(cuerpo, bg=TARJETA)
        fila.pack(fill="x", pady=(0, 8))
        self.elegir = Boton(fila, "Agregar archivos", estilo="secundario",
                            icono="archivo", command=self.seleccionar)
        self.elegir.pack(side="left")
        self.resumen = ttk.Label(fila, text="Ningún archivo en la lista", style="CardMuted.TLabel")
        self.resumen.pack(side="left", padx=(12, 0))

        panel_lista = PanelRedondeado(cuerpo, radio=8, px=8, py=4, fondo_exterior=TARJETA,
                                      relleno=TARJETA, borde=BORDE, empaquetar={"fill": "x"})
        self.lista = tk.Listbox(panel_lista.cuerpo, height=3, selectmode="browse", activestyle="none",
                                bg=TARJETA, fg=TEXTO, selectbackground=VINO_CLARO,
                                selectforeground=TEXTO, highlightthickness=0, relief="flat",
                                font=(FUENTE, 11), bd=0)
        self.lista.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        barra = ttk.Scrollbar(panel_lista.cuerpo, orient="vertical", command=self.lista.yview)
        barra.pack(side="right", fill="y")
        self.lista.configure(yscrollcommand=barra.set)

    def _tarjeta_configuracion(self, padre):
        cuerpo, _ = self._tarjeta(padre, "Configuración")
        bloque = tk.Frame(cuerpo, bg=TARJETA)
        bloque.pack(fill="x")
        ttk.Label(bloque, text="Encabezado de la nueva columna C",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(0, 4))
        self.cabecera = ttk.Entry(bloque, textvariable=self.encabezado)
        self.cabecera.pack(fill="x")

    def _acciones(self, padre):
        acciones = tk.Frame(padre, bg=FONDO)
        acciones.pack(fill="x", pady=(0, 4))
        self.procesar = Boton(acciones, "Procesar archivos", estilo="primario", icono="reproducir",
                              command=self.iniciar, fondo_exterior=FONDO)
        self.procesar.pack(side="left")
        self.guardar_btn = Boton(acciones, "Guardar como…", estilo="primario",
                                 command=self.guardar_como, fondo_exterior=FONDO)
        self.guardar_btn.configure(state="disabled")
        self.guardar_btn.pack(side="left", padx=(10, 0))
        self.abrir_resultado = Boton(acciones, "Abrir último resultado", estilo="secundario",
                                     command=self.abrir_ultimo, fondo_exterior=FONDO)
        self.abrir_resultado.configure(state="disabled")
        self.abrir_resultado.pack(side="left", padx=(10, 0))

        self.barra = ttk.Progressbar(acciones, style="Accent.Horizontal.TProgressbar")
        self.barra.pack(side="right", fill="x", expand=True, padx=(20, 0))

        self.etiqueta_estado = tk.Label(padre, textvariable=self.estado, bg=FONDO, fg=TENUE,
                                        font=(FUENTE, 10, "bold"), anchor="w", wraplength=900,
                                        justify="left")
        self.etiqueta_estado.pack(fill="x", pady=(2, 8))

    def _registro(self, padre):
        cuerpo, encabezado = self._tarjeta(padre, "Registro de resultados", expandir=True)
        self.btn_guardar_todos = Boton(encabezado, "Guardar todos", estilo="fantasma", icono="guardar",
                                       icono_derecha=True, command=self.guardar_todos)
        self.btn_guardar_todos.configure(state="disabled")
        self.btn_guardar_todos.pack(side="right")
        mono = _elegir_fuente(self, ("Cascadia Mono", "Consolas", "Menlo", "DejaVu Sans Mono", "Courier New"),
                              "Courier")
        panel_log = PanelRedondeado(cuerpo, expandir=True, radio=8, px=8, py=6,
                                    fondo_exterior=TARJETA, relleno=TARJETA, borde=BORDE,
                                    empaquetar={"fill": "both", "expand": True})
        self.log = tk.Text(panel_log.cuerpo, height=5, state="disabled", wrap="word",
                           bg=TARJETA, fg=TEXTO, relief="flat", bd=0, font=(mono, 11),
                           padx=8, pady=6, insertbackground=TEXTO, highlightthickness=0,
                           cursor="arrow")
        self.log.pack(side="left", fill="both", expand=True)
        barra = ttk.Scrollbar(panel_log.cuerpo, orient="vertical", command=self.log.yview)
        barra.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=barra.set)
        self.log.tag_configure("ok", foreground=EXITO)
        self.log.tag_configure("aviso", foreground=ADVERTENCIA)
        self.log.tag_configure("error", foreground=ERROR)
        self.log.bind("<Button-1>", self._clic_en_log)

    def _centrar(self, ancho, alto):
        self.update_idletasks()
        x = max(0, (self.winfo_screenwidth() - ancho) // 2)
        y = max(0, (self.winfo_screenheight() - alto) // 3)
        self.geometry(f"{ancho}x{alto}+{x}+{y}")

    def _poner_estado(self, texto, color=TENUE):
        self.estado.set(texto)
        self.etiqueta_estado.configure(fg=color)

    def _nuevo_enlace(self, prefijo):
        enlace = f"{prefijo}_{self._enlaces_log}"
        self._enlaces_log += 1
        self.log.tag_configure(enlace, foreground=VINO, underline=True)
        return enlace

    def _escribir_log(self, texto, resultado=None):
        self.log.configure(state="normal")
        pendiente = None
        if resultado is not None:
            pendiente = next((p for p in self._pendientes
                              if Path(p["temporal"]) == Path(resultado)), None)
        for linea in texto.splitlines():
            etiqueta = ()
            if linea.startswith("ERROR"):
                etiqueta = ("error",)
            elif linea.startswith("Aviso"):
                etiqueta = ("aviso",)
            elif linea.startswith("✓") or linea.startswith("Guardado"):
                etiqueta = ("ok",)
            if (pendiente is not None and linea.startswith("Resultado listo:")
                    and pendiente["ver_tag"] is None):
                # El resultado recién procesado ya se puede abrir (aunque no se haya
                # guardado) y también guardar individualmente desde este enlace.
                self.log.insert("end", linea + "   ", etiqueta)
                enlace_ver = self._nuevo_enlace("ver")
                self._rutas_log[enlace_ver] = str(pendiente["temporal"])
                pendiente["ver_tag"] = enlace_ver
                self.log.insert("end", "Ver resultado", (enlace_ver,))
                self.log.insert("end", "   ·   ", etiqueta)
                enlace_guardar = self._nuevo_enlace("guardar")
                self._acciones_log[enlace_guardar] = lambda p=pendiente: self._guardar_resultado(p)
                pendiente["guardar_tag"] = enlace_guardar
                self.log.insert("end", "Guardar como…", (enlace_guardar,))
                self.log.insert("end", "\n", etiqueta)
            elif resultado is not None and linea.startswith("Guardado:"):
                self.log.insert("end", linea + "   ", etiqueta)
                enlace = self._nuevo_enlace("resultado")
                self._rutas_log[enlace] = str(resultado)
                self.log.insert("end", "Ver resultado", (enlace,))
                self.log.insert("end", "\n")
            else:
                self.log.insert("end", linea + "\n", etiqueta)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _enlace_en(self, x, y):
        indice = self.log.index(f"@{x},{y}")
        return next((t for t in self.log.tag_names(indice)
                     if t in self._rutas_log or t in self._acciones_log), None)

    def _clic_en_log(self, evento):
        enlace = self._enlace_en(evento.x, evento.y)
        if enlace is not None:
            if enlace in self._rutas_log:
                self._abrir_archivo(self._rutas_log[enlace])
            elif enlace in self._acciones_log:
                self._acciones_log[enlace]()
            return "break"

    def _abrir_archivo(self, ruta):
        ruta = Path(ruta)
        if not ruta.is_file():
            messagebox.showinfo("Archivo no disponible", f"El resultado ya no está en esa carpeta:\n{ruta}")
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(ruta))
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(ruta)])
        except OSError as exc:
            messagebox.showerror("No se pudo abrir el resultado", str(exc))

    def _actualizar_resumen(self):
        total = len(self.archivos)
        self.resumen.configure(text="Ningún archivo en la lista" if total == 0
                               else f"{total} archivo{'s' if total != 1 else ''} en la lista")

    # ----------------------------------------------------------------- acciones
    def seleccionar(self):
        if self.ocupada:
            return
        archivos = filedialog.askopenfilenames(title="Agregar archivos", filetypes=[("Excel", "*.xlsx")])
        if not archivos:
            return
        existentes = {str(Path(a).resolve()) for a in self.archivos}
        agregados = 0
        for archivo in archivos:
            clave = str(Path(archivo).resolve())
            if clave in existentes:
                continue
            existentes.add(clave)
            self.archivos.append(archivo)
            self.lista.insert("end", archivo)
            agregados += 1
        if agregados:
            self.vaciar.configure(state="normal")
            self._actualizar_resumen()
            if agregados == 1:
                self._poner_estado(f"Se agregó 1 archivo. Total: {len(self.archivos)}.", VINO)
            else:
                self._poner_estado(f"Se agregaron {agregados} archivos. Total: {len(self.archivos)}.", VINO)
        else:
            self._poner_estado("Los archivos elegidos ya estaban en la lista.", TENUE)
        self.abrir_resultado.configure(state="normal" if self.ultimo_resultado else "disabled")

    def vaciar_lista(self):
        if self.ocupada:
            return
        self.archivos = []
        self.lista.delete(0, "end")
        self.vaciar.configure(state="disabled")
        self._actualizar_resumen()
        self._poner_estado("Selecciona los archivos para comenzar.")

    def iniciar(self):
        if not self.archivos:
            messagebox.showinfo("Faltan datos", "Selecciona uno o varios archivos para procesar.")
            return
        if self._carpeta_temporal is None or not self._carpeta_temporal.is_dir():
            self._carpeta_temporal = Path(tempfile.mkdtemp(prefix="aldana_"))
        self.ocupada = True
        self._lote_ok = []
        self.guardar_btn.configure(state="disabled")
        self.btn_guardar_todos.configure(state="disabled")
        for widget in (self.elegir, self.cabecera, self.procesar, self.vaciar):
            widget.configure(state="disabled")
        self.barra.configure(maximum=len(self.archivos), value=0)
        self._poner_estado("Procesando…", VINO)
        threading.Thread(target=self.trabajar,
                         args=(list(self.archivos), self._carpeta_temporal, self.encabezado.get()),
                         daemon=True).start()

    def trabajar(self, archivos, temporal, encabezado):
        correctos = 0
        for indice, archivo in enumerate(archivos, 1):
            ruta = None
            try:
                destino, registros, avisos = procesar_archivo(archivo, temporal, encabezado)
                ruta = str(destino)
                correctos += 1
                texto = f"✓ {Path(archivo).name}: {registros} registros.\n"
                texto += f"Resultado listo: {Path(destino).name}\n"
                texto += "".join(f"Aviso: {aviso}\n" for aviso in avisos)
                self.eventos.put(("pendiente", str(destino), str(archivo)))
            except Exception as exc:
                texto = f"ERROR · {Path(archivo).name}: {exc}\n"
            self.eventos.put(("archivo", indice, (texto, ruta)))
        self.eventos.put(("fin", correctos, len(archivos)))

    def recibir(self):
        try:
            while True:
                tipo, valor, detalle = self.eventos.get_nowait()
                if tipo == "pendiente":
                    self._pendientes.append({"temporal": Path(valor), "nombre": Path(valor).name,
                                             "origen": str(detalle), "ver_tag": None,
                                             "guardar_tag": None, "guardado": None})
                    self._lote_ok.append(str(detalle))
                    self.guardar_btn.configure(state="normal")
                    self.btn_guardar_todos.configure(state="normal")
                elif tipo == "archivo":
                    self.barra.configure(value=valor)
                    if isinstance(detalle, tuple):
                        texto, ruta = detalle
                    else:
                        texto, ruta = detalle, None
                    self._escribir_log(texto, ruta)
                else:
                    self.ocupada = False
                    errores = detalle - valor
                    if errores == 0:
                        mensaje = f"✓ Finalizado: {valor} correcto(s), 0 con error, listo para guardar. Usa «Guardar como…»."
                        self._poner_estado(mensaje, VINO)
                    else:
                        color = ADVERTENCIA if valor else ERROR
                        mensaje = f"Finalizado: {valor} correcto(s), {errores} con error. Revisa el detalle."
                        if self._pendientes:
                            mensaje += " Usa «Guardar como…» para guardar los resultados."
                        self._poner_estado(mensaje, color)
                    for widget in (self.elegir, self.cabecera, self.procesar):
                        widget.configure(state="normal")
                    # Los archivos ya procesados salen de la lista de entrada para no
                    # volver a procesarlos cuando se agregan nuevos más tarde.
                    self._quitar_de_lista(self._lote_ok)
                    self._lote_ok = []
                    self.vaciar.configure(state="normal" if self.archivos else "disabled")
                    estado_guardar = "normal" if self._pendientes else "disabled"
                    self.guardar_btn.configure(state=estado_guardar)
                    self.btn_guardar_todos.configure(state=estado_guardar)
        except queue.Empty:
            pass
        self.after(100, self.recibir)

    def _quitar_de_lista(self, rutas):
        claves = {str(Path(r).resolve()) for r in rutas}
        if not claves:
            return
        restantes = [a for a in self.archivos if str(Path(a).resolve()) not in claves]
        if len(restantes) == len(self.archivos):
            return
        self.archivos = restantes
        self.lista.delete(0, "end")
        for archivo in self.archivos:
            self.lista.insert("end", archivo)
        self._actualizar_resumen()

    def _elegir_destino(self, pendiente):
        origenes = {Path(p["origen"]).resolve() for p in self._pendientes}
        origenes |= {Path(a).resolve() for a in self.archivos}
        while True:
            destino = filedialog.asksaveasfilename(
                title="Guardar resultado como (.xlsx)",
                defaultextension=".xlsx",
                initialdir=self._ultima_carpeta,
                initialfile=pendiente["nombre"],
                filetypes=[("Excel", "*.xlsx")])
            if not destino:
                return None
            destino = Path(destino).expanduser()
            if destino.suffix.lower() != ".xlsx":
                destino = destino.with_suffix(".xlsx")
            if destino.resolve() in origenes:
                messagebox.showerror("No se puede sobrescribir",
                                     "Elegí otro nombre o carpeta: ese archivo es un original y no se modifica.")
                continue
            return destino

    def _actualizar_botones_guardar(self):
        estado = "normal" if self._pendientes else "disabled"
        self.guardar_btn.configure(state=estado)
        self.btn_guardar_todos.configure(state=estado)

    def _marcar_guardado(self, pendiente, destino):
        pendiente["guardado"] = Path(destino)
        enlace_ver = pendiente.get("ver_tag")
        if enlace_ver is not None:
            # El enlace «Ver resultado» sigue funcionando tras guardar: ahora
            # apunta al archivo definitivo y no al temporal eliminado.
            self._rutas_log[enlace_ver] = str(destino)
        enlace_guardar = pendiente.get("guardar_tag")
        if enlace_guardar is not None:
            pendiente["guardar_tag"] = None
            self._acciones_log.pop(enlace_guardar, None)
            rangos = self.log.tag_ranges(enlace_guardar)
            if rangos:
                self.log.configure(state="normal")
                inicio, fin = rangos[0], rangos[-1]
                self.log.delete(inicio, fin)
                self.log.insert(inicio, "Guardado", ("ok",))
                self.log.configure(state="disabled")
            self.log.tag_delete(enlace_guardar)

    def _guardar_en(self, pendiente, destino):
        temporal = Path(pendiente["temporal"])
        try:
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(temporal, destino)
        except OSError as exc:
            messagebox.showerror("No se pudo guardar", str(exc))
            return False
        temporal.unlink(missing_ok=True)
        self._ultima_carpeta = str(destino.parent)
        self.ultimo_resultado = destino
        self.abrir_resultado.configure(state="normal")
        self._marcar_guardado(pendiente, destino)
        self._escribir_log(f"Guardado: {destino}", str(destino))
        return True

    def _guardar_resultado(self, pendiente):
        if self.ocupada:
            return
        if pendiente.get("guardado") is not None:
            messagebox.showinfo("Resultado ya guardado",
                                f"Este resultado ya está guardado en:\n{pendiente['guardado']}")
            return
        if pendiente not in self._pendientes:
            return
        if not Path(pendiente["temporal"]).is_file():
            messagebox.showerror("No se pudo guardar", "El archivo temporal del resultado ya no está disponible.")
            return
        destino = self._elegir_destino(pendiente)
        if destino is None:
            return
        if not self._guardar_en(pendiente, destino):
            return
        self._pendientes = [p for p in self._pendientes if p is not pendiente]
        self._actualizar_botones_guardar()
        if self._pendientes:
            self._poner_estado(f"✓ Guardado: {destino}. Quedan {len(self._pendientes)} resultado(s) por guardar.", VINO)
        else:
            self._poner_estado(f"✓ Guardado: {destino}", VINO)

    def guardar_como(self):
        if self.ocupada or not self._pendientes:
            return
        pendientes = self._pendientes
        restantes, guardados = [], []
        for indice, pendiente in enumerate(pendientes):
            if not Path(pendiente["temporal"]).is_file():
                continue
            destino = self._elegir_destino(pendiente)
            if destino is None:
                restantes.extend(pendientes[indice:])
                break
            if not self._guardar_en(pendiente, destino):
                restantes.append(pendiente)
                continue
            guardados.append(destino)
        self._pendientes = restantes
        self._actualizar_botones_guardar()
        if guardados:
            if restantes:
                self._poner_estado(f"✓ Guardado: {guardados[-1]}. Quedan {len(restantes)} resultado(s) por guardar.", VINO)
            elif len(guardados) == 1:
                self._poner_estado(f"✓ Guardado: {guardados[-1]}", VINO)
            else:
                self._poner_estado(f"✓ Guardados {len(guardados)} resultados.", VINO)

    def guardar_todos(self):
        if self.ocupada or not self._pendientes:
            return
        carpeta = filedialog.askdirectory(title="Guardar todos los resultados en…",
                                          initialdir=self._ultima_carpeta)
        if not carpeta:
            return
        carpeta = Path(carpeta).expanduser()
        origenes = {Path(p["origen"]).resolve() for p in self._pendientes}
        origenes |= {Path(a).resolve() for a in self.archivos}
        restantes, guardados = [], []
        for pendiente in self._pendientes:
            if not Path(pendiente["temporal"]).is_file():
                continue
            base = Path(pendiente["nombre"])
            destino = carpeta / base.name
            contador = 2
            while destino.exists() or destino.resolve() in origenes:
                destino = carpeta / f"{base.stem}_{contador}{base.suffix}"
                contador += 1
            if not self._guardar_en(pendiente, destino):
                restantes.append(pendiente)
                continue
            guardados.append(destino)
        self._pendientes = restantes
        self._ultima_carpeta = str(carpeta)
        self._actualizar_botones_guardar()
        if guardados:
            if restantes:
                self._poner_estado(f"✓ Guardados {len(guardados)} resultado(s). Quedan {len(restantes)} por guardar.", VINO)
            elif len(guardados) == 1:
                self._poner_estado(f"✓ Guardado: {guardados[-1]}", VINO)
            else:
                self._poner_estado(f"✓ Guardados {len(guardados)} resultados en {carpeta}", VINO)

    def informar_error(self):
        actual = getattr(self, "_dialogo_informe", None)
        if actual is not None and actual.winfo_exists():
            actual.lift()
            actual.focus_force()
            return
        self._dialogo_informe = DialogoInforme(self)

    def abrir_ultimo(self):
        if self.ultimo_resultado is None:
            messagebox.showinfo("Sin resultado", "Procesa y guarda un archivo para abrir su resultado.")
            return
        self._abrir_archivo(self.ultimo_resultado)

    def cerrar(self):
        if self.ocupada:
            messagebox.showinfo("Proceso en curso", "Espera a que termine el procesamiento antes de cerrar.")
            return
        if self._pendientes and not messagebox.askyesno(
                "Resultados sin guardar", "Hay resultados procesados sin guardar. ¿Cerrar de todos modos?"):
            return
        if self._carpeta_temporal is not None:
            shutil.rmtree(self._carpeta_temporal, ignore_errors=True)
        self.destroy()


if __name__ == "__main__":
    Aplicacion().mainloop()
