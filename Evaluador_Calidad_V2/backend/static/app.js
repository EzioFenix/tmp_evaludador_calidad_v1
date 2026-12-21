"use strict";

const MENSAJES = {
  LOW_DPI: "Resolución baja (menos de 200 ppp). Es sólo un aviso: si el texto se lee, no resta.",
  UNDEREXPOSED: "Imagen muy oscura (subexpuesta).",
  OVEREXPOSED: "Imagen muy clara: el papel o el trazo se queman.",
  LOW_CONTRAST: "Poco contraste entre texto y fondo.",
  BLURRY_TEXT: "Texto borroso o desenfocado.",
  CLIPPED_MARGIN: "El contenido toca el borde: puede haber texto cortado.",
  DARK_BORDER: "Sombra o borde oscuro en la orilla.",
  HEAVY_SKEW: "Página inclinada.",
  INK_FAINT: "Tinta muy tenue.",
  INK_HEAVY: "Exceso de tinta o manchas.",
  NOISY: "Ruido o motas en el fondo.",
  GLARE: "Reflejos o zonas muy sobreexpuestas: pueden borrar el texto. Evita el flash y la luz directa.",
  PARTIAL_TEXT: "Una parte del texto no se puede leer: revisa la página.",
  UNREADABLE_TEXT: "Menos de la mitad del texto se puede leer: el OCR no lo extrae.",
  BLANK_PAGE: "Página en blanco.",
  BLACK_PAGE: "Página completamente negra.",
};
const NOMBRE_NOTA = { lectura: "Lectura (OCR)", reflejos: "Reflejos", resolucion: "Resolución", exposicion: "Exposición", nitidez: "Nitidez",
                      encuadre: "Encuadre", inclinacion: "Inclinación", tinta: "Tinta y ruido" };
const ESTADOS = { ok: "🟢 Legible", warning: "🟡 Posible lectura", reject: "🔴 Ilegible: reescanear", na: "N/A", blank: "En blanco", pendiente: "…" };
const PERMITIDAS = /\.(pdf|docx|xlsx|png|jpe?g|tiff?|webp|bmp|gif)$/i;
const SIMULTANEOS = 2;

const $ = (s) => document.querySelector(s);
const filas = [];            // {archivo, resultado, error, fila, detalle}
let filtro = "todos";
let hechos = 0;

fetch("/api/info").then((r) => r.json()).then((i) => {
  $("#limites").textContent =
    `Hasta ${i.max_mb} MB y ${i.max_paginas} páginas por archivo · mínimo ${i.dpi_minimo} ppp · puntaje de 1 a 100 % = parte del texto que se puede extraer · 🟢 ≥${i.umbral_ok}% legible · 🟡 más de ${i.umbral_aviso}% posible lectura · 🔴 ${i.umbral_aviso}% o menos: ilegible, vuelve a escanearlo. El documento vale lo que su peor página.`;
}).catch(() => {});

// ---------- entrada de archivos ----------
const zona = $("#zona");
$("#entrada").addEventListener("change", (e) => { agregar([...e.target.files]); e.target.value = ""; });
["dragenter", "dragover"].forEach((n) => zona.addEventListener(n, (e) => { e.preventDefault(); zona.classList.add("sobre"); }));
["dragleave", "drop"].forEach((n) => zona.addEventListener(n, (e) => { e.preventDefault(); zona.classList.remove("sobre"); }));
zona.addEventListener("drop", async (e) => {
  const items = [...e.dataTransfer.items].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry());
  const archivos = [];
  for (const it of items) if (it) await recorrer(it, archivos);
  agregar(archivos.length ? archivos : [...e.dataTransfer.files]);
});

async function recorrer(entrada, salida) {
  if (entrada.isFile) {
    salida.push(await new Promise((ok, mal) => entrada.file(ok, mal)));
  } else if (entrada.isDirectory) {
    const lector = entrada.createReader();
    for (;;) {   // readEntries devuelve por lotes hasta vaciarse
      const lote = await new Promise((ok, mal) => lector.readEntries(ok, mal));
      if (!lote.length) break;
      for (const hijo of lote) await recorrer(hijo, salida);
    }
  }
}

// ---------- cola ----------
let cola = [];
let activos = 0;

function agregar(archivos) {
  const validos = archivos.filter((f) => PERMITIDAS.test(f.name));
  for (const archivo of validos) {
    const fila = { archivo, resultado: null, error: null };
    filas.push(fila);
    cola.push(fila);
  }
  if (!validos.length) return;
  $("#resumen").hidden = false;
  $("#tabla").hidden = false;
  pintar();
  avanzar();
}

function avanzar() {
  while (activos < SIMULTANEOS && cola.length) {
    const fila = cola.shift();
    activos++;
    evaluar(fila).finally(() => { activos--; hechos++; avanzar(); actualizarResumen(); });
  }
}

async function evaluar(fila) {
  const cuerpo = new FormData();
  cuerpo.append("archivo", fila.archivo, fila.archivo.name);
  try {
    const r = await fetch(`/api/evaluar?depurar=${$("#depurar")?.checked ?? true}`, { method: "POST", body: cuerpo });
    const json = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(json.detail || `Error ${r.status}`);
    fila.resultado = json;
  } catch (e) {
    fila.error = e.message || String(e);
  }
  pintar();
}

// ---------- pintado ----------
const estadoDe = (f) => (f.error ? "reject" : f.resultado ? f.resultado.estado : "pendiente");
const html = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const codigos = (lista, clase = "") => lista.map((c) => `<span class="codigo ${clase}" title="${html(MENSAJES[c] || c)}">${c}</span>`).join("");
const color = (n) => (n >= 0.8 ? "var(--ok)" : n >= 0.5 ? "var(--aviso)" : "var(--malo)");

function actualizarResumen() {
  const total = filas.length;
  $("#avance").style.width = `${total ? (100 * hechos) / total : 0}%`;
  const cuenta = (e) => filas.filter((f) => estadoDe(f) === e).length;
  $("#conteo").textContent = `${hechos}/${total} evaluados · 🟢 ${cuenta("ok")} · 🟡 ${cuenta("warning")} · 🔴 ${cuenta("reject")} · ${cuenta("na")} N/A`;
}

function pintar() {
  actualizarResumen();
  const orden = { reject: 0, warning: 1, ok: 2, blank: 3, na: 4, pendiente: 5 };
  const visibles = filas
    .filter((f) => filtro === "todos" || estadoDe(f) === filtro)
    .sort((a, b) => orden[estadoDe(a)] - orden[estadoDe(b)] ||
      ((a.resultado?.puntaje ?? 101) - (b.resultado?.puntaje ?? 101)));
  const abiertas = new Set(filas.filter((f) => f.abierta).map((f) => f));
  const cuerpo = $("#tabla tbody");
  cuerpo.replaceChildren();
  for (const f of visibles) {
    const e = estadoDe(f);
    const r = f.resultado;
    const tr = document.createElement("tr");
    tr.className = "doc";
    tr.innerHTML = `
      <td class="nombre" title="${html(f.archivo.name)}">${html(f.archivo.webkitRelativePath || f.archivo.name)}</td>
      <td>${r ? r.paginas : ""}</td>
      <td>${r && r.puntaje != null ? `<span class="nota ${e}">${Math.round(r.puntaje)}%</span>` : "–"}</td>
      <td><span class="nota ${e}">${ESTADOS[e]}</span></td>
      <td>${f.error ? `<span class="error">${html(f.error)}</span>` : r ? codigos(r.problemas || []) + codigos(r.observaciones || [], "obs") : ""}</td>
      <td>${r ? (abiertas.has(f) ? "▾" : "▸") : ""}</td>`;
    cuerpo.append(tr);
    if (r) {
      tr.addEventListener("click", () => { f.abierta = !f.abierta; pintar(); });
      if (f.abierta) cuerpo.append(detalle(r));
    }
  }
}

const porcentaje = (x) => (x == null ? "–" : `${Math.round(x * 100)}%`);

// ---------- Modo prueba ----------
const colorLinea = (n) => (n >= 0.8 ? "#3caa28" : n >= 0.4 ? "#ffa500" : "#e62828");

// La pagina con sus cajas como vectores (nitidas con cualquier zoom). Coordenadas = las de la imagen analizada.
function svgPagina(d) {
  const huecos = d.huecos.map(([x0, y0, x1, y1]) => `<rect x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}" fill="rgba(230,40,40,.3)"/>`).join("");
  const reflejos = (d.reflejos || []).map(([x0, y0, x1, y1]) => `<rect x="${x0 * d.ancho}" y="${y0 * d.alto}" width="${(x1 - x0) * d.ancho}" height="${(y1 - y0) * d.alto}"
      fill="rgba(255,200,0,.28)" stroke="#e6a800" stroke-width="2" stroke-dasharray="6 4" vector-effect="non-scaling-stroke"><title>Reflejo / zona muy sobreexpuesta</title></rect>`).join("");
  const lineas = d.lineas.map((x) => `<polygon points="${x.caja.map((q) => q.join(",")).join(" ")}" fill="rgba(0,0,0,0.001)"
      stroke="${colorLinea(x.nota)}" stroke-width="${x.muestra ? 2.4 : 1.4}" vector-effect="non-scaling-stroke"
      ><title>${x.confianza.toFixed(2)} · ${x.muestra ? "en la muestra" : "fuera de la muestra"} · ${html(x.texto) || "(vacío)"}</title></polygon>`).join("");
  return `<svg class="pagina-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${d.ancho} ${d.alto}">
    <image href="${d.imagen}" width="${d.ancho}" height="${d.alto}"/>${huecos}${reflejos}${lineas}</svg>`;
}

function prueba(p) {
  const d = p.depuracion, c = p.calculo, l = p.lectura;
  if (!d && !c) return "";
  const calculo = !c ? "" : c.legibilidad == null
    ? `<p class="calculo"><strong>Cálculo:</strong> con menos de 3 líneas de texto detectadas no se mide la legibilidad;
        el puntaje es sólo la calidad de la imagen (${c.calidad_imagen})${c.tope != null ? ` · <b>tope ${c.tope}</b> por ${html(c.tope_por)}` : ""} → <b>${c.puntaje}</b></p>`
    : `<p class="calculo"><strong>Cálculo:</strong> legibilidad ${porcentaje(c.legibilidad)}
        ${l && l.cobertura != null ? `(lectura ${porcentaje(l.lectura)} × cobertura ${porcentaje(l.cobertura)})` : ""}
        → ${c.puntos_sin_imagen} puntos · la imagen (calidad ${c.calidad_imagen}) resta ${c.puntos_que_resta_la_imagen}
        ${c.tope != null ? `· <b>tope ${c.tope}</b> por ${html(c.tope_por)}` : ""} → <b>${c.puntaje}</b></p>`;
  if (!d) return `<div class="prueba">${calculo}</div>`;
  const peores = [...d.lineas].sort((a, b) => a.nota - b.nota).slice(0, 12).map((x) =>
    `<tr class="${x.nota >= 0.8 ? "bien" : x.nota >= 0.4 ? "dudosa" : "mal"}"><td>${x.confianza.toFixed(2)}</td><td>${x.muestra ? "●" : "○"}</td><td>${html(x.texto) || "<i>(vacío)</i>"}</td></tr>`).join("");
  return `<div class="prueba">
    <div class="prueba-img">
      <div class="ampliar" title="Clic para ampliar">${svgPagina(d)}<span class="lupa">🔍 Clic para ampliar y ver las cajas</span></div>
      <p class="leyenda"><span class="c verde"></span>se lee <span class="c ambar"></span>dudosa <span class="c rojo"></span>no se lee
        <span class="c hueco"></span>contenido que el detector no reconoció como texto <span class="c brillo"></span>reflejo / sobreexpuesto · línea gruesa = en la muestra del puntaje</p>
    </div>
    <div class="prueba-txt">
      ${calculo}
      <p class="calculo">Líneas detectadas: <b>${l.lineas}</b> · leídas para el puntaje: ${l.leidas} (●) ·
        si se leyeran todas: ${porcentaje(d.lectura_completa)} · zonas sin detectar: ${d.huecos.length}</p>
      <p class="calculo"><strong>Líneas peor leídas</strong> (confianza · en la muestra · texto que extrajo el OCR):</p>
      <table class="lineas"><tbody>${peores}</tbody></table>
    </div></div>`;
}

// ---------- Visor ampliado: zoom con botones o rueda, arrastrar para moverse ----------
function abrirVisor(svg) {
  const visor = document.createElement("div");
  visor.id = "visor";
  visor.innerHTML = `<div class="visor-barra">
      <button data-z="-" title="Alejar">−</button><button data-z="+" title="Acercar">+</button>
      <button data-z="ajustar">Ajustar</button><button data-z="1">100%</button><button data-z="2">200%</button><button data-z="3">300%</button>
      <span id="visor-zoom"></span>
      <span id="visor-info">Pasa el cursor sobre una caja para ver el texto que extrajo el OCR · rueda = zoom · arrastra para moverte</span>
      <button data-z="x" title="Cerrar (Esc)">✕</button></div>
    <div class="visor-area"></div>`;
  const area = visor.querySelector(".visor-area");
  const grande = svg.cloneNode(true);
  area.append(grande);
  document.body.append(visor);
  document.body.classList.add("con-visor");
  const natural = grande.viewBox.baseVal.width;          // pixeles de la imagen analizada
  const ajustado = () => Math.min(area.clientWidth - 24, (area.clientHeight - 24) * natural / grande.viewBox.baseVal.height);
  let ancho = ajustado();
  const poner = (nuevo, cx = area.clientWidth / 2, cy = area.clientHeight / 2) => {
    nuevo = Math.max(120, Math.min(nuevo, natural * 8));
    const k = nuevo / ancho;                              // mantiene fijo el punto bajo el cursor
    const x = (area.scrollLeft + cx) * k - cx, y = (area.scrollTop + cy) * k - cy;
    ancho = nuevo;
    grande.style.width = `${ancho}px`;
    area.scrollLeft = x; area.scrollTop = y;
    visor.querySelector("#visor-zoom").textContent = `${Math.round((100 * ancho) / natural)}%`;
  };
  poner(ancho);
  const cerrar = () => { visor.remove(); document.body.classList.remove("con-visor"); document.removeEventListener("keydown", tecla); };
  const tecla = (e) => { if (e.key === "Escape") cerrar(); };
  document.addEventListener("keydown", tecla);
  visor.querySelector(".visor-barra").addEventListener("click", (e) => {
    const z = e.target.dataset?.z;
    if (z === "x") cerrar();
    else if (z === "+") poner(ancho * 1.25);
    else if (z === "-") poner(ancho / 1.25);
    else if (z === "ajustar") poner(ajustado());
    else if (z) poner(natural * Number(z));
  });
  area.addEventListener("wheel", (e) => {
    e.preventDefault();
    const r = area.getBoundingClientRect();
    poner(ancho * (e.deltaY < 0 ? 1.15 : 1 / 1.15), e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  let arrastre = null;
  area.addEventListener("mousedown", (e) => { arrastre = { x: e.clientX, y: e.clientY, sx: area.scrollLeft, sy: area.scrollTop }; area.classList.add("arrastrando"); });
  window.addEventListener("mouseup", () => { arrastre = null; area.classList.remove("arrastrando"); });
  area.addEventListener("mousemove", (e) => {
    if (arrastre) { area.scrollLeft = arrastre.sx - (e.clientX - arrastre.x); area.scrollTop = arrastre.sy - (e.clientY - arrastre.y); }
  });
  area.addEventListener("mouseover", (e) => {
    const t = e.target.closest?.("polygon")?.querySelector("title");
    if (t) visor.querySelector("#visor-info").textContent = t.textContent;
  });
}
document.addEventListener("click", (e) => {
  const svg = e.target.closest?.(".ampliar")?.querySelector("svg");
  if (svg) abrirVisor(svg);
});

function detalle(r) {
  const tr = document.createElement("tr");
  tr.className = "detalle";
  const avisos = (r.avisos || []).map((a) => `<p class="avisos">⚠ ${html(a)}</p>`).join("");
  const paginas = (r.paginas_detalle || []).map((p) => {
    const e = p.estado;
    const mensajes = [...(p.problemas || []), ...(p.observaciones || [])].map((c) => `<li${(p.observaciones || []).includes(c) ? ' class="obs"' : ""}>${html(MENSAJES[c] || c)} <small>(${c})</small></li>`).join("");
    const barras = Object.entries(p.notas || {}).map(([k, n]) => n == null ? "" :
      `<div class="metrica"><span>${NOMBRE_NOTA[k] || k}</span><span class="b"><i style="width:${Math.round(n * 100)}%;background:${color(n)}"></i></span><span>${n.toFixed(2)}</span></div>`).join("");
    const l = p.lectura;
    const v = { ...(p.valores || {}) };
    if (l && l.legibilidad != null) v.texto_legible = `${Math.round(l.legibilidad * 100)}% (lectura ${Math.round(l.lectura * 100)}% × cobertura ${l.cobertura == null ? "–" : Math.round(l.cobertura * 100) + "%"})`;
    const valores = Object.entries(v).map(([k, x]) => `${k}: ${x}`).join(" · ");
    const tipo = p.tipo === "vacia" ? "Vacía" : `${p.origen === "digital" ? "digital · " : ""}${p.modo}${p.dpi ? ` · ${Math.round(p.dpi)} ppp${p.dpi_estimado ? " (estimados)" : ""}` : ""}`;
    return `<div class="pagina">
      ${p.depuracion ? "" : p.miniatura ? `<img alt="Página ${p.pagina}" src="${p.miniatura}">` : ""}
      <div class="cuerpo">
        <strong>Página ${p.pagina}</strong> ${p.puntaje != null ? `<span class="nota ${e}">${Math.round(p.puntaje)}%</span>` : `<span class="nota ${e}">${ESTADOS[e] || e}</span>`}
        <span class="suave"> ${html(tipo)} · ${p.ms} ms</span>
        ${mensajes ? `<ul class="mensajes">${mensajes}</ul>` : ""}
        <div class="metricas">${barras}</div>
        ${valores ? `<div class="valores">${html(valores)}</div>` : ""}
        ${prueba(p)}
      </div></div>`;
  }).join("");
  tr.innerHTML = `<td colspan="6">${avisos}${paginas}</td>`;
  return tr;
}

// ---------- filtros, CSV, limpiar ----------
document.querySelectorAll(".filtros button").forEach((b) => b.addEventListener("click", () => {
  filtro = b.dataset.f;
  document.querySelectorAll(".filtros button").forEach((x) => x.classList.toggle("activo", x === b));
  pintar();
}));

$("#limpiar").addEventListener("click", () => {
  cola = []; filas.length = 0; hechos = 0;
  $("#resumen").hidden = true; $("#tabla").hidden = true;
  pintar();
});

$("#csv").addEventListener("click", () => {
  const celda = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const columnas = ["archivo", "pagina", "estado_documento", "puntaje_documento", "estado_pagina", "puntaje_pagina",
                    "modo", "dpi", "problemas", "resolucion", "exposicion", "nitidez", "encuadre", "inclinacion", "tinta",
                    "papel_p95", "contraste", "nitidez_cruda", "tinta_borde_max", "sombra_borde_min", "angulo", "densidad_tinta", "ruido", "legibilidad", "observaciones", "lectura"];
  const lineas = [columnas.join(",")];
  for (const f of filas) {
    const r = f.resultado;
    if (!r) { lineas.push([f.archivo.name, "", f.error ? "error" : "", "", "", "", "", "", f.error || ""].map(celda).join(",")); continue; }
    for (const p of r.paginas_detalle.length ? r.paginas_detalle : [{}]) {
      const n = p.notas || {}, v = p.valores || {};
      lineas.push([r.archivo, p.pagina, r.estado, r.puntaje, p.estado, p.puntaje, p.modo, p.dpi, (p.problemas || []).join(" "),
        n.resolucion, n.exposicion, n.nitidez, n.encuadre, n.inclinacion, n.tinta,
        v.papel_p95, v.contraste, v.nitidez, v.tinta_borde_max, v.sombra_borde_min, v.angulo, v.densidad_tinta, v.ruido, v.legibilidad, (p.observaciones || []).join(" "), n.lectura].map(celda).join(","));
    }
  }
  const enlace = document.createElement("a");
  enlace.href = URL.createObjectURL(new Blob(["﻿" + lineas.join("\r\n")], { type: "text/csv;charset=utf-8" }));
  enlace.download = "calidad_escaneos.csv";
  enlace.click();
  URL.revokeObjectURL(enlace.href);
});
