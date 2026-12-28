const DAYS_ES = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"];

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export async function mountAdmin(appEl) {
  const brandEl = document.getElementById("brand-center-name");
  if (brandEl) brandEl.textContent = "Administración — Salud Lampa";
  const fontCtrl = document.getElementById("font-controls");
  if (fontCtrl) fontCtrl.style.display = "none";

  let token = localStorage.getItem("urgencia_admin_token") || "";
  let currentUser = null;
  let activeTab = "stats";
  let filters = { center_id: "", date_from: "", date_to: "", day_of_week: "", hour_from: "", hour_to: "" };
  let page = 1;

  async function api(url, options = {}) {
    const res = await fetch(url, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(options.headers || {})
      }
    });
    if (res.status === 401) {
      token = "";
      localStorage.removeItem("urgencia_admin_token");
      currentUser = null;
    }
    return res;
  }

  function buildQuery() {
    const p = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => { if (v !== "") p.set(k, v); });
    return p.toString();
  }

  function renderLogin(err = "") {
    appEl.innerHTML = `
      <section class="card" style="max-width:480px; margin: 20px auto;">
        <h1 class="title-main">Panel de Administración</h1>
        <p class="lead-text">Dirección de Salud de Lampa — Acceso para equipos autorizados.</p>
        ${err ? `<div class="error-msg">${err}</div>` : ""}
        <form id="login-form">
          <label class="kpi-label" style="display:block; margin-bottom:6px;">Correo electrónico</label>
          <input id="login-email" type="email" class="form-control" style="margin-bottom:14px;" placeholder="admin@saludlampa.cl" required />
          <label class="kpi-label" style="display:block; margin-bottom:6px;">Contraseña</label>
          <input id="login-pass" type="password" class="form-control" style="margin-bottom:18px;" placeholder="••••••••" required />
          <button type="submit" class="btn-primary">Ingresar al panel</button>
        </form>
      </section>
    `;
    document.getElementById("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = document.getElementById("login-email").value.trim();
      const password = document.getElementById("login-pass").value;
      const res = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
      const data = await res.json();
      if (!res.ok) return renderLogin(data.error || "Error al iniciar sesión");
      token = data.token;
      localStorage.setItem("urgencia_admin_token", token);
      await loadDashboard();
    });
  }

  async function loadDashboard() {
    const meRes = await api("/api/auth/me");
    if (!meRes.ok) return renderLogin();
    const meData = await meRes.json();
    currentUser = meData.user;
    renderShell();
  }

  async function renderShell() {
    const isGeneral = currentUser.role === "general_admin";
    appEl.innerHTML = `
      <div class="admin-header no-print">
        <div>
          <h1 class="title-main" style="margin:0;">Panel Estadístico — Urgencias Salud Lampa</h1>
          <div style="font-size:0.9rem; color:#475569;">Sesión: <strong>${currentUser.name}</strong> (${isGeneral ? "Administrador General" : (currentUser.centers.map((c) => c.name).join(", ") || "Usuario de Centro")})</div>
        </div>
        <div style="display:flex; gap:8px;">
          <button type="button" id="btn-change-pass" class="btn-sm">Cambiar contraseña</button>
          <button type="button" id="btn-logout" class="btn-sm">Cerrar sesión</button>
        </div>
      </div>

      <div class="admin-tabs no-print">
        <button type="button" class="btn-tab ${activeTab === "stats" ? "active" : ""}" data-tab="stats">Estadísticas y Gráficos</button>
        <button type="button" class="btn-tab ${activeTab === "responses" ? "active" : ""}" data-tab="responses">Respuestas y Comentarios</button>
        ${isGeneral ? `<button type="button" class="btn-tab ${activeTab === "manage" ? "active" : ""}" data-tab="manage">Centros y Usuarios</button>` : ""}
      </div>

      <div id="tab-content">Cargando...</div>
    `;

    document.getElementById("btn-change-pass").addEventListener("click", async () => {
      const newPass = prompt("Ingresa tu nueva contraseña (mínimo 6 caracteres):");
      if (!newPass) return;
      const res = await api("/api/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ new_password: newPass })
      });
      if (res.ok) alert("Contraseña actualizada correctamente.");
      else alert((await res.json()).error || "No se pudo cambiar la contraseña.");
    });

    document.getElementById("btn-logout").addEventListener("click", () => {
      token = "";
      localStorage.removeItem("urgencia_admin_token");
      renderLogin();
    });

    document.querySelectorAll("[data-tab]").forEach((b) => {
      b.addEventListener("click", () => {
        activeTab = b.getAttribute("data-tab");
        renderShell();
      });
    });

    const contentEl = document.getElementById("tab-content");
    if (activeTab === "stats") await renderStatsTab(contentEl);
    else if (activeTab === "responses") await renderResponsesTab(contentEl);
    else if (activeTab === "manage" && isGeneral) await renderManageTab(contentEl);
  }

  async function renderFilters(container, onApply) {
    const cRes = await api("/api/admin/centers");
    const cData = await cRes.json();
    const centers = cData.centers || [];

    const div = document.createElement("div");
    div.className = "card no-print";
    div.innerHTML = `
      <div class="filters-grid">
        <div>
          <label class="kpi-label">Centro de salud</label>
          <select id="f-center" class="form-control">
            <option value="">Todos los permitidos</option>
            ${centers.map((c) => `<option value="${c.id}" ${filters.center_id == c.id ? "selected" : ""}>${c.name}</option>`).join("")}
          </select>
        </div>
        <div>
          <label class="kpi-label">Desde</label>
          <input id="f-from" type="date" class="form-control" value="${filters.date_from}" />
        </div>
        <div>
          <label class="kpi-label">Hasta</label>
          <input id="f-to" type="date" class="form-control" value="${filters.date_to}" />
        </div>
        <div>
          <label class="kpi-label">Día de la semana</label>
          <select id="f-day" class="form-control">
            <option value="">Todos</option>
            ${DAYS_ES.map((d, i) => `<option value="${i}" ${filters.day_of_week === String(i) ? "selected" : ""}>${d}</option>`).join("")}
          </select>
        </div>
        <div>
          <label class="kpi-label">Hora desde (0-23)</label>
          <input id="f-hfrom" type="number" min="0" max="23" class="form-control" value="${filters.hour_from}" placeholder="0" />
        </div>
        <div>
          <label class="kpi-label">Hora hasta (0-23)</label>
          <input id="f-hto" type="number" min="0" max="23" class="form-control" value="${filters.hour_to}" placeholder="23" />
        </div>
      </div>
      <div style="display:flex; flex-wrap:wrap; gap:8px; margin-bottom:10px;">
        <button type="button" id="btn-q-today" class="btn-sm">Hoy</button>
        <button type="button" id="btn-q-7d" class="btn-sm">Últimos 7 días</button>
        <button type="button" id="btn-q-month" class="btn-sm">Este mes</button>
      </div>
      <div style="display:flex; flex-wrap:wrap; gap:10px;">
        <button type="button" id="btn-apply-filters" class="btn-sm primary">Aplicar filtros</button>
        <button type="button" id="btn-clear-filters" class="btn-sm">Limpiar</button>
        <button type="button" id="btn-csv" class="btn-sm primary">Descargar CSV (Excel Chile)</button>
        <button type="button" id="btn-pdf" class="btn-sm">Exportar a PDF</button>
      </div>
    `;
    container.appendChild(div);

    const setQuickDates = (from, to) => {
      filters.date_from = from;
      filters.date_to = to;
      page = 1;
      onApply();
    };
    const todayStr = new Date().toISOString().slice(0, 10);
    div.querySelector("#btn-q-today").addEventListener("click", () => setQuickDates(todayStr, todayStr));
    div.querySelector("#btn-q-7d").addEventListener("click", () => {
      const d = new Date();
      d.setDate(d.getDate() - 6);
      setQuickDates(d.toISOString().slice(0, 10), todayStr);
    });
    div.querySelector("#btn-q-month").addEventListener("click", () => {
      const d = new Date();
      const first = new Date(d.getFullYear(), d.getMonth(), 1).toISOString().slice(0, 10);
      setQuickDates(first, todayStr);
    });

    div.querySelector("#btn-apply-filters").addEventListener("click", () => {
      filters.center_id = div.querySelector("#f-center").value;
      filters.date_from = div.querySelector("#f-from").value;
      filters.date_to = div.querySelector("#f-to").value;
      filters.day_of_week = div.querySelector("#f-day").value;
      filters.hour_from = div.querySelector("#f-hfrom").value;
      filters.hour_to = div.querySelector("#f-hto").value;
      page = 1;
      onApply();
    });

    div.querySelector("#btn-clear-filters").addEventListener("click", () => {
      filters = { center_id: "", date_from: "", date_to: "", day_of_week: "", hour_from: "", hour_to: "" };
      page = 1;
      onApply();
    });

    div.querySelector("#btn-csv").addEventListener("click", async () => {
      const res = await api(`/api/admin/export.csv?${buildQuery()}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `encuesta_cosam_lampa_${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    });

    div.querySelector("#btn-pdf").addEventListener("click", () => window.print());
  }

  async function renderStatsTab(container) {
    container.innerHTML = "";
    await renderFilters(container, () => renderStatsTab(container));

    const res = await api(`/api/admin/stats?${buildQuery()}`);
    const data = await res.json();
    const { kpis, dimensions, by_weekday, by_hour, heatmap, timeline, center_comparison } = data;

    const maxHeat = Math.max(1, ...heatmap.flat());

    const numericDims = dimensions.filter((d) => d.avg !== undefined && kpis.total > 0);
    const bestDim = numericDims.length ? numericDims.reduce((a, b) => (a.avg >= b.avg ? a : b)) : null;
    const worstDim = numericDims.length ? numericDims.reduce((a, b) => (a.avg <= b.avg ? a : b)) : null;
    const summaryText = kpis.total === 0
      ? "Aún no hay respuestas registradas en el período seleccionado."
      : `Resumen Ejecutivo: Se registraron ${kpis.total} encuestas, con una satisfacción general promedio de ${kpis.avg_general.toFixed(2)} / 5 y un ${kpis.positive_pct.toFixed(2)}% de evaluación positiva. El día de mayor participación fue ${kpis.peak_day} y el horario pico fue a las ${kpis.peak_hour}.` +
        (bestDim ? ` Dimensión mejor evaluada: ${bestDim.label} (${bestDim.avg.toFixed(2)} / 5).` : "") +
        (worstDim && worstDim !== bestDim ? ` Aspecto con mayor oportunidad de mejora: ${worstDim.label} (${worstDim.avg.toFixed(2)} / 5).` : "");

    const statsWrap = document.createElement("div");
    statsWrap.innerHTML = `
      <div class="card" style="background:#F0FDF4; border-color:#86EFAC;">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:8px;">
          <h2 style="margin:0; font-size:1.1rem; color:#15803D;">Resumen Ejecutivo Automático</h2>
          <button type="button" id="btn-copy-summary" class="btn-sm primary no-print">Copiar resumen</button>
        </div>
        <p id="exec-summary-text" style="margin:0; font-size:0.95rem; line-height:1.5;">${summaryText}</p>
      </div>

      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Total de respuestas</div><div class="kpi-value">${kpis.total}</div></div>
        <div class="kpi-card"><div class="kpi-label">Promedio satisfacción general</div><div class="kpi-value">${kpis.avg_general.toFixed(2)} / 5</div></div>
        <div class="kpi-card"><div class="kpi-label">% Evaluación positiva (Bien + Muy bien)</div><div class="kpi-value">${kpis.positive_pct.toFixed(2)}%</div></div>
        <div class="kpi-card"><div class="kpi-label">Día con mayor participación</div><div class="kpi-value">${kpis.peak_day}</div></div>
        <div class="kpi-card"><div class="kpi-label">Horario pico</div><div class="kpi-value">${kpis.peak_hour}</div></div>
      </div>

      <div class="card">
        <h2 style="margin-top:0;">Desglose por Pregunta y Dimensión</h2>
        <div class="dims-grid">
          ${dimensions.map((d) => `
            <div class="dim-card">
              <div class="dim-header">
                <div class="dim-title">${d.label}</div>
                ${d.avg !== undefined ? `<span class="dim-badge">Prom: ${d.avg.toFixed(2)} / 5</span>` : ""}
              </div>
              ${d.items.map((it) => {
                let barColor = "#1D5F5B";
                const optLower = it.option.toLowerCase();
                if (optLower.includes("totalmente en desacuerdo") || optLower === "1" || optLower === "2") barColor = "#DC2626";
                else if (optLower.includes("en desacuerdo") || optLower === "3") barColor = "#D97706";
                else if (optLower.includes("de acuerdo") || optLower === "4" || optLower === "5") barColor = "#15803D";
                return `
                  <div class="bar-row">
                    <div class="bar-label" title="${it.option}">${it.option}</div>
                    <div class="bar-track"><div class="bar-fill" style="width:${it.pct}%; background:${barColor};"></div></div>
                    <div class="bar-val">${it.count} (${it.pct.toFixed(2)}%)</div>
                  </div>
                `;
              }).join("")}
            </div>
          `).join("")}
        </div>
      </div>

      <div class="card">
        <h2 style="margin-top:0;">Actividad por Día de la Semana</h2>
        ${by_weekday.map((w) => `
          <div class="bar-row">
            <div class="bar-label">${w.day}</div>
            <div class="bar-track"><div class="bar-fill" style="width:${w.pct}%; background:#1D4E6B;"></div></div>
            <div class="bar-val">${w.count} (${w.pct.toFixed(2)}%)</div>
          </div>
        `).join("")}
      </div>

      <div class="card">
        <h2 style="margin-top:0;">Actividad por Hora del Día (00:00 - 23:00)</h2>
        <div class="vchart">
          ${(() => {
            const maxH = Math.max(1, ...by_hour.map((x) => x.count));
            return by_hour.map((h) => {
              const heightPct = Math.round((h.count / maxH) * 100);
              return `
                <div class="vbar-col" title="${h.hour}: ${h.count} (${h.pct.toFixed(2)}%)">
                  <div class="vbar-val">${h.count > 0 ? h.count : ""}</div>
                  <div class="vbar-fill" style="height:${heightPct}%;"></div>
                  <div class="vbar-lbl">${String(h.hour_index).padStart(2, "0")}</div>
                </div>
              `;
            }).join("");
          })()}
        </div>
      </div>

      <div class="card">
        <h2 style="margin-top:0;">Mapa de Calor (Día de la semana × Hora del día)</h2>
        <div class="heatmap-wrap">
          <table class="heatmap-table">
            <thead>
              <tr>
                <th>Día \\ Hora</th>
                ${Array.from({ length: 24 }, (_, h) => `<th>${String(h).padStart(2, "0")}</th>`).join("")}
              </tr>
            </thead>
            <tbody>
              ${DAYS_ES.map((day, dIdx) => `
                <tr>
                  <th style="text-align:left;">${day}</th>
                  ${heatmap[dIdx].map((cnt) => {
                    const alpha = cnt === 0 ? 0.04 : 0.18 + (cnt / maxHeat) * 0.78;
                    const color = cnt > maxHeat * 0.5 ? "#FFFFFF" : "#1A202C";
                    return `<td style="background:rgba(29, 95, 91, ${alpha.toFixed(2)}); color:${color}; font-weight:700;">${cnt}</td>`;
                  }).join("")}
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2 style="margin-top:0;">Evolución Temporal (Respuestas por Día)</h2>
        ${timeline.length === 0 ? "<p>Sin datos en el rango seleccionado.</p>" : timeline.map((t) => `
          <div class="bar-row">
            <div class="bar-label">${t.date}</div>
            <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, t.count * 10)}%;"></div></div>
            <div class="bar-val">${t.count} resp.</div>
          </div>
        `).join("")}
      </div>

      ${center_comparison.length > 0 ? `
        <div class="card">
          <h2 style="margin-top:0;">Comparativa entre Centros de Salud</h2>
          <table class="data-table">
            <thead><tr><th>Centro</th><th>Respuestas</th><th>Promedio General</th><th>% Evaluación Positiva</th></tr></thead>
            <tbody>
              ${center_comparison.map((c) => `
                <tr>
                  <td><strong>${c.center_name}</strong></td>
                  <td>${c.count}</td>
                  <td>${c.avg_general.toFixed(2)} / 5</td>
                  <td>${c.positive_pct.toFixed(2)}%</td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      ` : ""}
    `;
    container.appendChild(statsWrap);
    const btnCopy = statsWrap.querySelector("#btn-copy-summary");
    if (btnCopy) {
      btnCopy.addEventListener("click", () => {
        navigator.clipboard?.writeText(summaryText).then(() => {
          btnCopy.textContent = "¡Copiado!";
          setTimeout(() => { btnCopy.textContent = "Copiar resumen"; }, 2000);
        });
      });
    }
  }

  async function renderResponsesTab(container) {
    container.innerHTML = "";
    await renderFilters(container, () => renderResponsesTab(container));

    const res = await api(`/api/admin/responses?page=${page}&limit=15&${buildQuery()}`);
    const data = await res.json();
    const totalPages = Math.max(1, Math.ceil(data.total / data.limit));

    const card = document.createElement("div");
    card.className = "card";
    card.innerHTML = `
      <div style="display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:10px; margin-bottom:12px;">
        <h2 style="margin:0;">Respuestas Individuales (${data.total})</h2>
        <label style="display:flex; align-items:center; gap:6px; font-weight:700; cursor:pointer;">
          <input type="checkbox" id="chk-alerts" /> Solo alertas (nota 1–2 o con comentario)
        </label>
      </div>
      <div style="overflow-x:auto;">
        <table class="data-table">
          <thead>
            <tr>
              <th>Fecha/Hora (Chile)</th>
              <th>Centro</th>
              <th>Quién responde</th>
              <th>Satisfacción (1-5)</th>
              <th>Limpieza (1-5)</th>
              <th>Infraestructura (1-5)</th>
              <th>Comentario</th>
            </tr>
          </thead>
          <tbody id="responses-tbody">
            ${data.responses.map((r) => {
              const isAlert = (r.q17_satisfaccion > 0 && r.q17_satisfaccion <= 2) || Boolean(r.q18_abierta);
              return `
              <tr class="${isAlert ? "row-alert" : ""}" data-alert="${isAlert ? "1" : "0"}">
                <td>${r.created_at_chile}</td>
                <td>${r.center_name}</td>
                <td>${(r.answers && r.answers.q1_quien) || "—"}</td>
                <td><strong>${r.q17_satisfaccion || "—"}</strong></td>
                <td>${(r.answers && r.answers.q19_limpieza) || "—"}</td>
                <td>${(r.answers && r.answers.q22_infraestructura) || "—"}</td>
                <td>${r.q18_abierta || "—"}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
      <div style="display:flex; justify-content:space-between; align-items:center; margin-top:14px;">
        <button type="button" id="prev-page" class="btn-sm" ${page <= 1 ? "disabled" : ""}>Anterior</button>
        <span>Página ${page} de ${totalPages}</span>
        <button type="button" id="next-page" class="btn-sm" ${page >= totalPages ? "disabled" : ""}>Siguiente</button>
      </div>
    `;
    container.appendChild(card);

    card.querySelector("#chk-alerts").addEventListener("change", (e) => {
      const onlyAlerts = e.target.checked;
      card.querySelectorAll("#responses-tbody tr").forEach((tr) => {
        tr.style.display = (!onlyAlerts || tr.dataset.alert === "1") ? "" : "none";
      });
    });

    card.querySelector("#prev-page").addEventListener("click", () => { if (page > 1) { page--; renderResponsesTab(container); } });
    card.querySelector("#next-page").addEventListener("click", () => { if (page < totalPages) { page++; renderResponsesTab(container); } });
  }

  async function renderManageTab(container) {
    const [cRes, uRes] = await Promise.all([api("/api/admin/centers"), api("/api/admin/users")]);
    const centers = (await cRes.json()).centers || [];
    const users = (await uRes.json()).users || [];

    container.innerHTML = `
      <div class="card">
        <h2 style="margin-top:0;">Centros de Salud y Enlaces Directos</h2>
        <table class="data-table" style="margin-bottom:16px;">
          <thead><tr><th>Centro</th><th>Enlace de encuesta</th><th>Estado</th><th>Acción</th></tr></thead>
          <tbody>
            ${centers.map((c) => `
              <tr>
                <td><strong>${c.name}</strong></td>
                <td><code>/encuesta/${c.slug}</code></td>
                <td>${c.active ? "Activo" : "Inactivo"}</td>
                <td style="display:flex; gap:6px; flex-wrap:wrap;">
                  <button type="button" class="btn-sm btn-qr" data-slug="${c.slug}" data-name="${c.name}">Ver QR</button>
                  <button type="button" class="btn-sm btn-toggle-center" data-id="${c.id}" data-name="${c.name}" data-active="${c.active ? 0 : 1}">
                    ${c.active ? "Desactivar" : "Activar"}
                  </button>
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>

      <div class="card">
        <h2 style="margin-top:0;">Respaldo y Restauración de Base de Datos (SQLite)</h2>
        <p style="font-size:0.9rem; color:#475569;">Descarga una copia completa de la base de datos o restaura un respaldo previo (<code>.db</code>).</p>
        <div style="display:flex; flex-wrap:wrap; gap:12px; align-items:center;">
          <button type="button" id="btn-db-download" class="btn-sm primary">Descargar Base de Datos (.db)</button>
          <input type="file" id="db-file-input" accept=".db,.sqlite" class="form-control" style="max-width:280px;" />
          <button type="button" id="btn-db-restore" class="btn-sm danger">Subir y Restaurar</button>
        </div>
      </div>

      <div class="card">
        <h2 style="margin-top:0;">Crear Usuario de Centro</h2>
        <form id="create-user-form" style="display:grid; gap:10px; max-width:500px; margin-bottom:20px;">
          <input id="u-name" class="form-control" placeholder="Nombre completo" required />
          <input id="u-email" type="email" class="form-control" placeholder="Correo electrónico" required />
          <input id="u-pass" type="password" class="form-control" placeholder="Contraseña (mín. 6 caracteres)" required />
          <select id="u-role" class="form-control">
            <option value="center_user">Usuario de Centro de Salud</option>
            <option value="general_admin">Administrador General</option>
          </select>
          <label class="kpi-label">Asignar centro:</label>
          <select id="u-center" class="form-control">
            ${centers.map((c) => `<option value="${c.id}">${c.name}</option>`).join("")}
          </select>
          <button type="submit" class="btn-sm primary">Crear usuario</button>
        </form>

        <h3>Usuarios registrados</h3>
        <table class="data-table">
          <thead><tr><th>Nombre</th><th>Correo</th><th>Rol</th><th>Centros asignados</th><th>Acción</th></tr></thead>
          <tbody>
            ${users.map((u) => `
              <tr>
                <td>${u.name}</td>
                <td>${u.email}</td>
                <td>${u.role === "general_admin" ? "Administrador General" : "Usuario de Centro"}</td>
                <td>${u.centers.map((c) => c.name).join(", ") || "Todos (Global)"}</td>
                <td>
                  ${u.id !== currentUser.id ? `<button type="button" class="btn-sm danger btn-delete-user" data-id="${u.id}" data-name="${u.name}">Eliminar</button>` : `<span style="color:#64748B; font-size:0.82rem;">Sesión actual</span>`}
                </td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;

    container.querySelector("#btn-db-download").addEventListener("click", async () => {
      const res = await api("/api/admin/db-backup");
      if (!res.ok) return alert("No se pudo descargar la base de datos.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `respaldo_encuesta_cosam_lampa_${new Date().toISOString().slice(0, 10)}.db`;
      a.click();
      URL.revokeObjectURL(url);
    });

    container.querySelector("#btn-db-restore").addEventListener("click", async () => {
      const file = container.querySelector("#db-file-input").files[0];
      if (!file) return alert("Selecciona un archivo .db primero.");
      if (!confirm("¿Seguro que deseas reemplazar la base de datos actual con este respaldo?")) return;
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let bin = "";
      for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
      const data_b64 = btoa(bin);
      const res = await api("/api/admin/db-restore", {
        method: "POST",
        body: JSON.stringify({ data_b64 })
      });
      if (res.ok) {
        alert("Base de datos restaurada correctamente.");
        window.location.reload();
      } else {
        alert((await res.json()).error || "Error al restaurar la base de datos.");
      }
    });

    container.querySelectorAll(".btn-qr").forEach((btn) => {
      btn.addEventListener("click", () => {
        const url = `${window.location.origin}/encuesta/${btn.dataset.slug}`;
        const qrUrl = `https://api.qrserver.com/v1/create-qr-code/?size=260x260&data=${encodeURIComponent(url)}`;
        const win = window.open("", "_blank", "width=360,height=420");
        if (win) {
          win.document.write(`<html><body style="font-family:sans-serif;text-align:center;padding:20px;"><h2>${btn.dataset.name}</h2><img src="${qrUrl}" alt="QR" /><p style="font-size:12px;">${url}</p><button onclick="window.print()" style="padding:10px 20px;font-weight:bold;">Imprimir QR</button></body></html>`);
        }
      });
    });

    container.querySelectorAll(".btn-toggle-center").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await api(`/api/admin/centers/${btn.dataset.id}`, {
          method: "PUT",
          body: JSON.stringify({ name: btn.dataset.name, active: btn.dataset.active === "1" })
        });
        renderManageTab(container);
      });
    });

    container.querySelectorAll(".btn-delete-user").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!confirm(`¿Seguro que deseas eliminar al usuario "${btn.dataset.name}"?`)) return;
        const res = await api(`/api/admin/users/${btn.dataset.id}`, { method: "DELETE" });
        if (res.ok) renderManageTab(container);
        else alert((await res.json()).error || "No se pudo eliminar el usuario");
      });
    });

    container.querySelector("#create-user-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const res = await api("/api/admin/users", {
        method: "POST",
        body: JSON.stringify({
          name: document.getElementById("u-name").value.trim(),
          email: document.getElementById("u-email").value.trim(),
          password: document.getElementById("u-pass").value,
          role: document.getElementById("u-role").value,
          center_ids: [Number(document.getElementById("u-center").value)]
        })
      });
      if (res.ok) renderManageTab(container);
      else alert((await res.json()).error || "Error al crear usuario");
    });
  }

  if (token) await loadDashboard();
  else renderLogin();
}
