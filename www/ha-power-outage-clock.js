// ha-power-outage-clock.js
// Годинник відключень для Home Assistant (пакет ha-outage-clock, v0.1.0).
// Покладіть файл у <config>/www/ha-power-outage-clock.js
// і додайте ресурс /local/ha-power-outage-clock.js (JavaScript module).
// Режим роботи — тільки entity (sensor.ha_power_outage_schedule).

class HaHaPowerOutageClockCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._config = {};
    this.scheduleData = { today: [], tomorrow: [] };
    // Статус дня від Yasno (EmergencyShutdowns тощо) — null, поки
    // дані не отримано. Картка показує аварійний режим окремо.
    this.dayStatus = null;
    // Смужки історії змін ({ today: [48 списків], tomorrow: [48 списків] })
    // — з атрибута slivers сутності (сенсор рахує їх зі своїх попередніх даних).
    this.slivers = { today: [], tomorrow: [] };
    this.globalStats = { confirmed: 0, possible: 0, available: 0, lastUpdate: '', queue: '—' };
    this._darkMode = false;
    this.currentOuterRingInner = 145;
    this._lastEntityUpdate = null; 
  }

  set hass(hass) {
    this._hass = hass;
    
    // 1. Спочатку обробка теми
    const newDarkMode = hass.themes.darkMode;
    if (newDarkMode !== this._darkMode) {
      this._darkMode = newDarkMode;
      const card = this.shadowRoot.querySelector('ha-card');
      if (card) {
        if (newDarkMode) {
          card.classList.add('dark');
        } else {
          card.classList.remove('dark');
        }
      }
    }

    // 2. ВАЖЛИВО: Спочатку ініціалізуємо картку (створюємо DOM), якщо її ще немає
    if (!this.content) {
      this._initCard();
    }

    // 3. Тільки ТЕПЕР перевіряємо дані з сутності та оновлюємо їх
    if (this._config.entity) {
      const stateObj = hass.states[this._config.entity];
      if (stateObj) {
        // Ключ зміни — last_updated сутності (точність до секунди),
        // а НЕ атрибут lastUpdate (точність до хвилини). Два перерахунки
        // обгортки в межах однієї хвилини дають однаковий lastUpdate,
        // і картка пропускає оновлення секторів (перевірено 2026-11-09:
        // два натискання генератора підряд — друге не перемалювалось,
        // допоміг тільки Ctrl+Shift+R). last_updated міняється при
        // кожному записі стану/атрибутів, тому ловить і такі випадки.
        // Побічний ефект: картка перемальовується і при /15-хвилинному
        // перерахунку без змін даних — це дешево і безпечно.
        const currentUpdate = stateObj.last_updated || stateObj.attributes.lastUpdate;
        
        // Якщо це перше завантаження або дані змінились - оновлюємо
        if (currentUpdate !== this._lastEntityUpdate) {
          this._lastEntityUpdate = currentUpdate;
          this._fetchData();
        }
      }
    }

    // 4. Оновлюємо стрілку годинника
    this._updateClock();
  }

  setConfig(config) {
    if (!config.entity) {
      throw new Error('You need to define entity in the card configuration.');
    }
    this._config = config;

    // Режим entity: чекаємо на `set hass`.
    // Запускаємо таймер стрілки
    if (!this._interval) {
        this._interval = setInterval(() => this._updateClock(), 1000);
    }
  }

  disconnectedCallback() {
    if (this._interval) {
        clearInterval(this._interval);
        this._interval = null;
    }
  }

  _initCard() {
    const shadow = this.shadowRoot;
    if (shadow.querySelector('ha-card')) return; // Захист від повторної ініціалізації

    const card = document.createElement('ha-card');
    const style = document.createElement('style');
    style.textContent = `
      ha-card {
        background-color: #ffffff;
        color: #1e293b;
        padding: 16px;
      }
      ha-card.dark {
        background-color: #1c1c1c;
        color: #ffffff;
      }
      .sector, .hour-label { transition: filter 0.3s ease, opacity 0.3s ease, fill 0.5s; }
      /* Минулі години — точні кольори за статусом і темою.
         CSS fill перебиває атрибут fill сектора;
         brightness-фільтр прибрано.
         Клин минулої частини поточної години (overlay) не чіпаємо. */
      .past.st-on { fill: #C8F0D7; }
      .past.st-off { fill: #FCCFD2; }
      .past.st-maybe { fill: #E4E8ED; }
      ha-card.dark .past.st-on { fill: #1E5733; }
      ha-card.dark .past.st-off { fill: #66292A; }
      ha-card.dark .past.st-maybe { fill: #59626e; }
      .hour-label { font-size: 18px; font-weight: 700; user-select: none; pointer-events: none; fill: #475569; }
      ha-card.dark .hour-label { fill: #d1d5db; }
      .center-time { font-size: 42px; font-weight: bold; text-anchor: middle; font-variant-numeric: tabular-nums; }
      .center-status { font-size: 20px; text-anchor: middle; font-weight: 700; letter-spacing: 0.8px; }
      .center-meta { font-size: 20px; text-anchor: middle; fill: #64748b; font-weight: 600; }
      .stats-text { font-size: 20px; font-weight: 700; text-anchor: middle; }
      /* Напис черги під статистикою: 30px, той самий
         сірий колір, що й «Оновлено». */
      .queue-text { font-size: 30px; text-anchor: middle; fill: #64748b; font-weight: 600; }
      /* drop-shadow прибрано: тіні нема, а клин — це смужки.
         Сама риска «зараз» лишається. */
      #clock-hand { stroke-width: 5; stroke-linecap: round; transition: transform 1s linear; stroke: #1e293b; }
      ha-card.dark #clock-hand { stroke: #ffffff; }
      #clock-face-bg { fill: #f8fafc; }
      ha-card.dark #clock-face-bg { fill: #212121; }
      .inner-ring-group { will-change: transform, opacity; transform-origin: 275px 275px; }
      @media (max-width: 640px) {
        .hour-label { font-size: 22px; }
        .center-time { font-size: 38px; }
        .center-status { font-size: 18px; }
        .queue-text { font-size: 26px; }
      }
    `;
    card.appendChild(style);

    const container = document.createElement('div');
    container.className = 'relative w-full max-w-[550px] aspect-square flex-shrink-0';
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.id = 'clock-svg';
    svg.setAttribute('width', '100%');
    svg.setAttribute('height', '100%');
    svg.setAttribute('viewBox', '0 0 550 550');

    const mainContainer = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    mainContainer.id = 'main-container';

    const outerRingGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    outerRingGroup.id = 'outer-ring-group';
    mainContainer.appendChild(outerRingGroup);

    const currentHourOverlay = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    currentHourOverlay.id = 'current-hour-overlay';
    currentHourOverlay.setAttribute('pointer-events', 'none');
    mainContainer.appendChild(currentHourOverlay);

    const hourLabelsGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    hourLabelsGroup.id = 'hour-labels-group';
    mainContainer.appendChild(hourLabelsGroup);

    const innerRingGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    innerRingGroup.id = 'inner-ring-group';
    innerRingGroup.classList.add('inner-ring-group');
    innerRingGroup.style.opacity = '0';
    innerRingGroup.style.transform = 'scale(0.6)';
    mainContainer.appendChild(innerRingGroup);

    const clockFaceBg = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    clockFaceBg.id = 'clock-face-bg';
    clockFaceBg.setAttribute('cx', '275');
    clockFaceBg.setAttribute('cy', '275');
    clockFaceBg.setAttribute('r', '140');
    mainContainer.appendChild(clockFaceBg);

    const handWrapper = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    handWrapper.id = 'hand-wrapper';
    handWrapper.setAttribute('transform-origin', '275 275');
    const clockHand = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    clockHand.id = 'clock-hand';
    clockHand.setAttribute('x1', '275');
    clockHand.setAttribute('y1', '134');
    clockHand.setAttribute('x2', '275');
    clockHand.setAttribute('y2', '28');
    clockHand.setAttribute('transform-origin', '275 275');
    handWrapper.appendChild(clockHand);
    mainContainer.appendChild(handWrapper);

    const centerGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    centerGroup.id = 'center-group';
    centerGroup.setAttribute('text-anchor', 'middle');

    const updatedLabel = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    updatedLabel.id = 'updated-label';
    updatedLabel.classList.add('center-meta');
    updatedLabel.setAttribute('x', '275');
    updatedLabel.setAttribute('y', '210');
    updatedLabel.textContent = 'Завантаження...';
    centerGroup.appendChild(updatedLabel);

    const statusLabel = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    statusLabel.id = 'status-label';
    statusLabel.classList.add('center-status');
    statusLabel.setAttribute('x', '275');
    statusLabel.setAttribute('y', '265');
    centerGroup.appendChild(statusLabel);

    const countdownDisplay = document.createElementNS('http://www.w3.org/2000/svg', 'text');
    countdownDisplay.id = 'countdown-display';
    countdownDisplay.classList.add('center-time');
    countdownDisplay.setAttribute('x', '275');
    countdownDisplay.setAttribute('y', '308');
    centerGroup.appendChild(countdownDisplay);

    mainContainer.appendChild(centerGroup);

    const statsGroup = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    statsGroup.id = 'stats-group';
    statsGroup.setAttribute('transform', 'translate(275, 335)');
    mainContainer.appendChild(statsGroup);

    svg.appendChild(mainContainer);
    container.appendChild(svg);
    card.appendChild(container);
    shadow.appendChild(card);

    this.outerGroup = outerRingGroup;
    this.labelsGroup = hourLabelsGroup;
    this.overlay = currentHourOverlay;
    this.clockFaceBg = clockFaceBg; // радіус плашки зменшується під смужки завтра
    this.clockHand = clockHand;
    this.statusLabel = statusLabel;
    this.countdownDisplay = countdownDisplay;
    this.statsGroup = statsGroup;
    this.updatedLabel = updatedLabel;
    this.innerGroup = innerRingGroup;

    if (this._hass && this._hass.themes.darkMode) {
      card.classList.add('dark');
    }

    this.content = true;
    this._renderLabels();
    this._updateHandPosition();
  }

  async _fetchData() {
    // Захист: якщо DOM не створено, не пробуємо рендерити
    if (!this.content || !this.updatedLabel) return;

    try {
      let result;

      if (this._config.entity) {
        // --- Data Source: HA Entity ---
        if (!this._hass) return;
        const stateObj = this._hass.states[this._config.entity];
        
        if (!stateObj) {
          this.updatedLabel.textContent = 'Сутність не знайдено';
          return;
        }

        if (stateObj.state === 'unavailable' || stateObj.state === 'unknown') {
             this.updatedLabel.textContent = 'Дані недоступні';
             return;
        }

        result = {
          data: stateObj.attributes.data,
          stats: stateObj.attributes.stats,
          lastUpdate: stateObj.attributes.lastUpdate,
          queue: stateObj.attributes.queue,
          slivers: stateObj.attributes.slivers,
        };

      } else {
        return;
      }

      // Check if data is valid
      if (!result || !result.data || !result.data.days) {
        // Не кидаємо помилку, просто пишемо статус, щоб не крашити картку
        console.warn("Invalid data structure", result);
        this.updatedLabel.textContent = 'Невірний формат даних';
        return;
      }
      
      const currentDay = result.data.days.find(d => d.type === "current");
      if (!currentDay) {
          this.updatedLabel.textContent = 'Графік відсутній';
          return;
      }

      const statusMap = {
        "confirmed_disconnection": "off",
        "possible_disconnection": "maybe",
        "available": "on"
      };

      this.scheduleData.today = currentDay.schedule.map(item => {
        let period = "full";
        if (item.period) {
          const [start, end] = item.period.split('–');
          const startMin = parseInt(start.split(':')[1]);
          const endMin = parseInt(end.split(':')[1]);
          if (startMin === 30) period = "second_half";
          else if (endMin === 30) period = "first_half";
        }
        return {
          status: statusMap[item.status] || "on",
          period: period
        };
      });

      const tomorrowDay = result.data.days.find(d => d.type === "other");
      this.scheduleData.tomorrow = []; // Reset tomorrow data
      if (tomorrowDay) {
        this.scheduleData.tomorrow = tomorrowDay.schedule.map(item => {
          let period = "full";
          if (item.period) {
            const [start, end] = item.period.split('–');
            const startMin = parseInt(start.split(':')[1]);
            const endMin = parseInt(end.split(':')[1]);
            if (startMin === 30) period = "second_half";
            else if (endMin === 30) period = "first_half";
          }
          return {
            status: statusMap[item.status] || "on",
            period: period
          };
        });
      }

      const stats = (result.stats && result.stats[0]) ? result.stats[0] : {};
      // Смужки історії (з атрибута slivers). Нормалізуємо: об'єкт, JSON-рядок
      // або відсутність — у всіх випадках 48 списків на день.
      this.slivers = this._normalizeSlivers(result.slivers);
      // Черга — з атрибута queue; якщо його нема — з data.queue
      // ("3.2 черга" → перше слово).
      const queueRaw = result.queue ||
        (result.data && result.data.queue) || '—';
      this.globalStats = {
        confirmed: stats.confirmed || 0,
        possible: stats.possible || 0,
        available: stats.available || 0,
        lastUpdate: result.lastUpdate,
        queue: String(queueRaw).split(' ')[0] || '2.1'
      };
      // Статус дня від Yasno (EmergencyShutdowns тощо).
      this.dayStatus = (result.data && result.data.dayStatus) || null;

      this._renderRing();
      this._renderStats();
      this._updateClock();
      
      if (this.scheduleData.tomorrow.length > 0) {
        this._renderRingGeneral(this.scheduleData.tomorrow, this.innerGroup, 145, 187, this.slivers.tomorrow, 'in');
        // Не перезапускати анімацію, якщо кільце вже звужене
        // (інакше кожне оновлення сенсора — ривок 145→195).
        if (this.currentOuterRingInner < 190) {
          this.animateViewTransition('TO_COLLAPSED');
        }
      } else {
        // Раніше тут тільки чистилось внутрішнє
        // кільце, а currentOuterRingInner лишався 195 — зовнішнє
        // кільце лишалось вузьким до повного рефрешу сторінки.
        // Тепер: якщо кільце звужене — анімуємо розширення до 145;
        // TO_EXPANDED сам чистить innerGroup наприкінці.
        if (this.currentOuterRingInner > 150) {
          this.animateViewTransition('TO_EXPANDED');
        } else {
          this.innerGroup.innerHTML = '';
        }
      }
      // Радіус центральної плашки — під смужки завтра.
      this._updateFaceRadius();

    } catch (err) {
      console.error("Data Error:", err);
      if (this.updatedLabel) {
          this.updatedLabel.textContent = 'Помилка оновлення';
      }
    }
  }

  polarToCartesian(cx, cy, radius, angleInDegrees) {
    const rad = (angleInDegrees - 90) * Math.PI / 180.0;
    return { x: cx + (radius * Math.cos(rad)), y: cy + (radius * Math.sin(rad)) };
  }

  describeCustomArc(x, y, iR, oR, startA, endA, options = {}) {
    const { padStart = true, padEnd = true, roundStart = true, roundEnd = true } = options;
    const sA = startA + (padStart ? 0.6 : 0), eA = endA - (padEnd ? 0.6 : 0);
    if (eA <= sA) return "";
    const oAS = (roundStart ? 5 / oR : 0) * (180 / Math.PI), oAE = (roundEnd ? 5 / oR : 0) * (180 / Math.PI);
    const iAS = (roundStart ? 5 / iR : 0) * (180 / Math.PI), iAE = (roundEnd ? 5 / iR : 0) * (180 / Math.PI);
    const p1 = this.polarToCartesian(x, y, oR, sA + oAS), p2 = this.polarToCartesian(x, y, oR, eA - oAE);
    const p5 = this.polarToCartesian(x, y, iR, eA - iAE), p6 = this.polarToCartesian(x, y, iR, sA + iAS);
    const lA = (eA - sA) > 180 ? 1 : 0;
    let d = `M ${p1.x} ${p1.y} A ${oR} ${oR} 0 ${lA} 1 ${p2.x} ${p2.y}`;
    if (roundEnd) {
      const p3 = this.polarToCartesian(x, y, oR - 5, eA), p4 = this.polarToCartesian(x, y, iR + 5, eA);
      d += ` Q ${this.polarToCartesian(x, y, oR, eA).x} ${this.polarToCartesian(x, y, oR, eA).y} ${p3.x} ${p3.y} L ${p4.x} ${p4.y} Q ${this.polarToCartesian(x, y, iR, eA).x} ${this.polarToCartesian(x, y, iR, eA).y} ${p5.x} ${p5.y}`;
    } else {
      d += ` L ${this.polarToCartesian(x, y, oR, eA).x} ${this.polarToCartesian(x, y, oR, eA).y} L ${this.polarToCartesian(x, y, iR, eA).x} ${this.polarToCartesian(x, y, iR, eA).y}`;
    }
    d += ` A ${iR} ${iR} 0 ${lA} 0 ${p6.x} ${p6.y}`;
    if (roundStart) {
      const p7 = this.polarToCartesian(x, y, iR + 5, sA), p8 = this.polarToCartesian(x, y, oR - 5, sA);
      d += ` Q ${this.polarToCartesian(x, y, iR, sA).x} ${this.polarToCartesian(x, y, iR, sA).y} ${p7.x} ${p7.y} L ${p8.x} ${p8.y} Q ${this.polarToCartesian(x, y, oR, sA).x} ${this.polarToCartesian(x, y, oR, sA).y} ${p1.x} ${p1.y}`;
    } else {
      d += ` L ${this.polarToCartesian(x, y, iR, sA).x} ${this.polarToCartesian(x, y, iR, sA).y} L ${p1.x} ${p1.y}`;
    }
    return d + " Z";
  }

  // Нормалізація смужок історії ({ today: [48], tomorrow: [48] }).
  // Сенсор віддає масиви статусів ('on'/'off'/'maybe'); якщо slivers
  // нема — порожні списки (смужок нема, годинник як раніше).
  _normalizeSlivers(raw) {
    const empty = () => Array.from({ length: 48 }, () => []);
    const out = { today: empty(), tomorrow: empty() };
    try {
      let v = raw;
      if (typeof v === 'string') v = JSON.parse(v);
      if (!v || typeof v !== 'object') return out;
      for (const day of ['today', 'tomorrow']) {
        const arr = v[day];
        if (!Array.isArray(arr)) continue;
        for (let i = 0; i < 48 && i < arr.length; i++) {
          if (Array.isArray(arr[i])) {
            out[day][i] = arr[i].filter((s) => ['on', 'off', 'maybe'].includes(s));
          }
        }
      }
    } catch (_) { /* лишаємо порожні */ }
    return out;
  }

  // Радіус центральної плашки — зменшується, щоб смужки завтра
  // (всередину) влізли.
  _updateFaceRadius() {
    if (!this.clockFaceBg) return;
    const maxTom = (this.slivers.tomorrow || []).reduce((mx, l) => Math.max(mx, (l || []).length), 0);
    const faceR = Math.max(100, Math.min(140, 145 - maxTom * 4 - 2));
    this.clockFaceBg.setAttribute('r', String(faceR));
  }

  _renderRing() {
    // Захист: якщо група не створена
    if (!this.outerGroup) return;
    this._renderRingGeneral(this.scheduleData.today, this.outerGroup, this.currentOuterRingInner, 240, this.slivers.today, 'out');
  }

  // Шари історії — копія сектора зі зсувом.
  // Старий стан — ПОВНИЙ клин півгодини з тими самими заокругленнями,
  // що й сектор, зміщений на 4px за шар (назовні — сьогодні, всередину —
  // завтра) і намальований ПІД новим сектором: видно тільки смужку 4px,
  // що виглядає з-під нього, з тими самими заокругленнями. Найсвіжіший
  // шар — найближче до сектора (4px), найстаріший — найдалі.
  // slivers — 48 списків кольорів (найсвіжіший першим).
  _renderRingGeneral(data, group, iR, oR, slivers, dir) {
    if (!group) return;
    group.innerHTML = '';
    const centerX = 275, centerY = 275;
    const COLORS = { on: '#22c55e', off: '#ef4444', maybe: '#94a3b8' };
    const SLIVER_W = 4;
    const MAX_SLV = dir === 'out' ? 6 : 10;
    data.forEach((item, i) => {
      const s = (i * 360) / 24, mid = s + 7.5, e = ((i + 1) * 360) / 24;
      const draw = (start, end, status, opts = {}) => {
        const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
        // Клас статусу — щоб .past перефарбовував сектор у
        // точний колір минулих годин своєї теми (див. CSS вище).
        p.classList.add("sector", "st-" + status);
        p.dataset.hour = i;
        p.setAttribute("d", this.describeCustomArc(centerX, centerY, iR, oR, start, end, opts));
        p.setAttribute("fill", COLORS[status]);
        group.appendChild(p);
      };

      // Шари старого кольору для половини half (0..47): повний клин
      // півгодини, зміщений на (k+1)*4px. Від найстарішого до
      // найсвіжішого — потім новий сектор поверх. Минулі години —
      // Минулі години — точний колір через клас .past + st-* (dataset.hour + _updateClock).
      const drawSliverLayers = (half) => {
        if (!slivers) return;
        const list = (slivers[half] || []).slice(0, MAX_SLV);
        if (!list.length) return;
        const hour = Math.floor(half / 2);
        const first = half % 2 === 0;
        const a0 = hour * 15 + (first ? 0 : 7.5);
        const a1 = a0 + 7.5;
        const o = first
          ? { padStart: true, padEnd: false, roundStart: true, roundEnd: false }
          : { padStart: false, padEnd: true, roundStart: false, roundEnd: true };
        for (let k = list.length - 1; k >= 0; k--) {
          const shift = (k + 1) * SLIVER_W;
          const siR = dir === 'out' ? iR + shift : iR - shift;
          const soR = dir === 'out' ? oR + shift : oR - shift;
          const d = this.describeCustomArc(centerX, centerY, siR, soR, a0, a1, o);
          if (!d) continue;
          const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
          p.classList.add("sector", "sliver", "st-" + list[k]);
          p.dataset.hour = hour;
          p.setAttribute("d", d);
          p.setAttribute("fill", COLORS[list[k]]);
          group.appendChild(p);
        }
      };

      // Шари — СПОЧАТКУ (під сектором), потім сам сектор.
      drawSliverLayers(i * 2);
      drawSliverLayers(i * 2 + 1);
      if (item.period === 'full') {
        draw(s, e, item.status);
      } else {
        const opp = item.status === 'off' ? 'on' : (item.status === 'on' ? 'off' : 'on');
        if (item.period === 'first_half') {
          draw(s, mid, item.status, { padEnd: false, roundEnd: false });
          draw(mid, e, opp, { padStart: false, roundStart: false });
        } else {
          draw(s, mid, opp, { padEnd: false, roundEnd: false });
          draw(mid, e, item.status, { padStart: false, roundStart: false });
        }
      }
    });
  }

  _renderLabels() {
    if (!this.labelsGroup) return;
    this.labelsGroup.innerHTML = '';
    const centerX = 275, centerY = 275, outerR = 240;
    for (let i = 0; i < 24; i++) {
      const lp = this.polarToCartesian(centerX, centerY, outerR + 25, (i * 360) / 24);
      const t = document.createElementNS("http://www.w3.org/2000/svg", "text");
      t.setAttribute("x", lp.x); t.setAttribute("y", lp.y);
      t.setAttribute("text-anchor", "middle"); t.setAttribute("dominant-baseline", "middle");
      t.classList.add("hour-label");
      t.dataset.hour = i; t.textContent = i;
      this.labelsGroup.appendChild(t);
    }
  }

  _renderStats() {
    if (!this.statsGroup) return;
    this.statsGroup.innerHTML = '';
    // Сірий нуль (possible) — того ж кольору, що й текст "Оновлено" (.center-meta #64748b).
    const COLORS = { on: '#22c55e', off: '#ef4444', maybe: '#64748b' };
    const items = [
      { color: COLORS.on, count: this.globalStats.available },
      { color: COLORS.off, count: this.globalStats.confirmed },
      { color: COLORS.maybe, count: this.globalStats.possible }
    ];
    items.forEach((it, idx) => {
      const t = document.createElementNS("http://www.w3.org/2000/svg", 'text');
      t.setAttribute('x', -45 + idx * 45); t.setAttribute('y', 5);
      t.setAttribute('class', 'stats-text');
      t.setAttribute('fill', it.color);
      t.textContent = it.count;
      this.statsGroup.appendChild(t);
    });

    // Черга під статистикою (30px): той самий
    // сірий колір, що й текст "Оновлено" (#64748b). y=37 (абс. 372):
    // крок від статистики (y=5) — 32, як і інші кроки центральної
    // колонки, тож написи вирівняно симетрично.
    const q = document.createElementNS("http://www.w3.org/2000/svg", 'text');
    q.setAttribute('x', 0); q.setAttribute('y', 37);
    q.setAttribute('class', 'queue-text');
    q.textContent = 'Черга ' + (this.globalStats.queue || '—');
    this.statsGroup.appendChild(q);
    
    if (this.globalStats.lastUpdate) {
        // lastUpdate від обгортки — у форматі "ДД.ММ.РРРР ГГ:ХХ", парсимо його
        // напряму рядком: new Date() у різних браузерах може переплутати день
        // і місяць, а години/хвилини від цього не залежать.
        const m = String(this.globalStats.lastUpdate).match(/^(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})$/);
        let timeStr;
        let dateStr = '';

        if (m) {
            timeStr = m[4] + ':' + m[5];
            dateStr = m[1] + '.' + m[2] + '.' + m[3];
        } else {
            const date = new Date(this.globalStats.lastUpdate);
            if (!isNaN(date.getTime())) {
                timeStr = date.getHours().toString().padStart(2, '0') + ':'
                        + date.getMinutes().toString().padStart(2, '0');
            } else {
                timeStr = this.globalStats.lastUpdate;
            }
        }

        // Очищаємо попередній вміст
        this.updatedLabel.textContent = '';

        // Перший рядок
        const tspan1 = document.createElementNS("http://www.w3.org/2000/svg", "tspan");
        tspan1.textContent = 'Оновлено: ';
        this.updatedLabel.appendChild(tspan1);

        // Другий рядок
        const tspan2 = document.createElementNS("http://www.w3.org/2000/svg", "tspan");
        tspan2.setAttribute("x", "275");          // той самий x, що й у <text>
        tspan2.setAttribute("dy", "1.2em");       // відстань вниз (1.2em ≈ нормальний інтервал)
        tspan2.textContent = dateStr ? timeStr + ' ' + dateStr : timeStr;
        this.updatedLabel.appendChild(tspan2);
    }
  }

  getStatusAt(schedule, h, m) {
    if (!schedule[h % 24]) return 'on';
    const item = schedule[h % 24];
    if (item.period === 'full') return item.status;
    const isFirst = m < 30;
    const opp = item.status === 'off' ? 'on' : (item.status === 'on' ? 'off' : 'on');
    return (item.period === 'first_half' ? (isFirst ? item.status : opp) : (isFirst ? opp : item.status));
  }

  _updateClock() {
    if (!this.content || this.scheduleData.today.length === 0) return;
    const now = new Date(), h = now.getHours(), m = now.getMinutes(), s = now.getSeconds();
    const angle = (h * 15) + (m * 0.25) + (s * (0.25/60));
    
    if (this.clockHand) this.clockHand.setAttribute("transform", `rotate(${angle})`);
    
    if (this.outerGroup) {
        this.outerGroup.querySelectorAll('.sector').forEach(el => {
        if (parseInt(el.dataset.hour) < h) el.classList.add('past');
        else el.classList.remove('past');
        });
    }
    
    // закоментовано, щоб не затемнювати позначки годин
    // if (this.labelsGroup) {
    //     this.labelsGroup.querySelectorAll('.hour-label').forEach(el => {
    //     if (parseInt(el.dataset.hour) < h) el.classList.add('past');
    //     else el.classList.remove('past');
    //     });
    // }

    const centerX = 275, centerY = 275, outerR = 264;
    // Клин минулої частини поточної години — до r=264:
    // смужки-шари виступають за кільце до 240 + 6*4,
    // і overlay до 240 їх не приглушував — позаду стрілки лишались
    // яскравими, хоча сектор під ними був приглушений. Розширення
    // безпечне: поза кільцем і смужками — фон картки, а overlay і є
    // кольором фону (з прозорістю, див. нижче).
    const d = this.describeCustomArc(centerX, centerY, this.currentOuterRingInner, outerR, h * 15, angle, { roundStart: true, roundEnd: false });
    if (this.overlay) {
        this.overlay.setAttribute("d", d || "");
        const isDark = this._hass ? this._hass.themes.darkMode : false;
        // Клин минулої частини поточної години НЕ чіпаємо
        // (рішення користувача, п.2) — лишається блідим, як був:
        // колір фону картки, світла 0.75, темна 0.65.
        this.overlay.setAttribute("fill", isDark ? "rgba(28, 28, 28, 0.65)" : "rgba(255, 255, 255, 0.75)");
    }

    const current = this.getStatusAt(this.scheduleData.today, h, m);
    // Сірі слоти (possible) рахуємо відключенням — і відлік ДО нього, і відлік
    // ДО ВВІМКНЕННЯ всередині нього (рішення користувача 2026-11-09).
    const isOutage = current === 'off' || current === 'maybe';
    const isOutageStatus = (st) => st === 'off' || st === 'maybe';
    // Аварійні відключення: Yasno не публікує плановий графік,
    // кільце сіре (день невідомий). По центру — прямий текст
    // замість відліку: відлік до півночі був би брехнею.
    if (this.dayStatus && this.dayStatus.today === 'EmergencyShutdowns') {
      if (this.statusLabel) {
        this.statusLabel.textContent = '';
        if (this.countdownDisplay) {
          const NS = 'http://www.w3.org/2000/svg';
          this.countdownDisplay.textContent = '';
          this.countdownDisplay.style.fill = '#ef4444';
          this.countdownDisplay.style.fontSize = '28px';
          const line1 = document.createElementNS(NS, 'tspan');
          line1.setAttribute('x', '275');
          line1.setAttribute('y', '276');
          line1.textContent = 'АВАРІЙНІ';
          const line2 = document.createElementNS(NS, 'tspan');
          line2.setAttribute('x', '275');
          line2.setAttribute('dy', '1.2em');
          line2.textContent = 'ВІДКЛЮЧЕННЯ';
          this.countdownDisplay.appendChild(line1);
          this.countdownDisplay.appendChild(line2);
        }
      }
      return;
    }
    let total = 0;
    let cH = h;
    let cM = m;
    let currentSchedule = this.scheduleData.today;
    let crossedMidnight = false;
    for (let i = 1; i <= 1440 * 2; i++) {
      cM++;
      if (cM >= 60) {
        cM = 0;
        cH++;
        if (cH >= 24) {
          cH = 0;
          if (!crossedMidnight) {
            crossedMidnight = true;
            if (this.scheduleData.tomorrow.length > 0) {
              currentSchedule = this.scheduleData.tomorrow;
            } else {
              currentSchedule = []; // Assume all 'on' if no tomorrow data
            }
          }
        }
      }
      const nextStatus = currentSchedule.length === 0 ? 'on' : this.getStatusAt(currentSchedule, cH, cM);
      if (isOutage ? !isOutageStatus(nextStatus) : isOutageStatus(nextStatus)) {
        total = i;
        break;
      }
    }
    
    const remHrs = Math.floor(total / 60), remMins = total % 60, remSecs = 60 - s;
    if (this.statusLabel) {
        const COLORS = { on: '#22c55e', off: '#ef4444', maybe: '#94a3b8' };
        if (!isOutage && total === 0) {
          // Попереду нема ні підтверджених, ні можливих відключень —
          // два рядки по центру, замість незрозумілого "--:--:--"
          // (рішення користувача 2026-11-09).
          this.statusLabel.textContent = '';
          if (this.countdownDisplay) {
            const NS = 'http://www.w3.org/2000/svg';
            this.countdownDisplay.textContent = '';
            this.countdownDisplay.style.fill = COLORS.on;
            this.countdownDisplay.style.fontSize = '28px';
            const line1 = document.createElementNS(NS, 'tspan');
            line1.setAttribute('x', '275');
            line1.setAttribute('y', '276');
            line1.textContent = 'ВІДКЛЮЧЕНЬ';
            const line2 = document.createElementNS(NS, 'tspan');
            line2.setAttribute('x', '275');
            line2.setAttribute('dy', '1.2em');
            line2.textContent = 'НЕ ЗАПЛАНОВАНО';
            this.countdownDisplay.appendChild(line1);
            this.countdownDisplay.appendChild(line2);
          }
        } else {
          this.statusLabel.textContent = isOutage ? "ДО ВВІМКНЕННЯ" : "ДО ВІДКЛЮЧЕННЯ";
          const col = isOutage ? COLORS.on : COLORS.off;
          this.statusLabel.style.fill = col;
          if (this.countdownDisplay) {
              this.countdownDisplay.style.fill = col;
              this.countdownDisplay.style.fontSize = '';
              this.countdownDisplay.textContent = total > 0 ? `${remHrs}:${remMins.toString().padStart(2, '0')}:${(remSecs === 60 ? 0 : remSecs).toString().padStart(2, '0')}` : "--:--:--";
          }
        }
    }
  }

  _updateHandPosition() {
    if (!this.clockHand) return;
    // Риска «зараз» трохи виходить за краї кільця з обох боків
    // (як в оригіналі): інакше заокруглені кути секторів і
    // згладжування візуально «з'їдають» кінці і риска виглядає коротшою.
    const handInnerEnd = 275 - this.currentOuterRingInner + 4;
    const handOuterEnd = 28;
    this.clockHand.setAttribute('y1', handInnerEnd);
    this.clockHand.setAttribute('y2', handOuterEnd);
  }

  animateViewTransition(mode) {
    if (!this.innerGroup) return;
    const startTime = performance.now();
    const duration = 800;
    const outerRingInnerExpanded = 145;          // повне кільце (100%)
    const outerRingInnerCollapsed = 195;         // зовнішнє кільце стає тоншим, innerR = 195
    const ease = t => t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;

    const animate = (timestamp) => {
      const progress = (timestamp - startTime) / duration;
      const t = Math.min(progress, 1);
      const easedT = ease(t);

      if (mode === 'TO_COLLAPSED') {
        this.currentOuterRingInner = outerRingInnerExpanded + easedT * (outerRingInnerCollapsed - outerRingInnerExpanded);
        this.innerGroup.style.opacity = easedT;
        this.innerGroup.style.transform = `scale(${0.6 + easedT * 0.4})`;
      } else if (mode === 'TO_EXPANDED') {
        this.currentOuterRingInner = outerRingInnerCollapsed - easedT * (outerRingInnerCollapsed - outerRingInnerExpanded);
        this.innerGroup.style.opacity = 1 - easedT;
        this.innerGroup.style.transform = `scale(${1 - easedT * 0.4})`;
      }

      this._renderRing();
      this._updateHandPosition();

      if (t < 1) {
        requestAnimationFrame(animate);
      } else {
        if (mode === 'TO_EXPANDED') {
          this.innerGroup.innerHTML = '';
        }
      }
    };

    if (mode === 'TO_COLLAPSED') {
      this.innerGroup.style.display = 'block';
    }

    requestAnimationFrame(animate);
  }

  getCardSize() {
    return 3; // Adjust based on size
  }

  static getConfigElement() {
    return document.createElement('ha-power-outage-clock-editor');
  }

  static getStubConfig() {
    return { entity: 'sensor.ha_power_outage_schedule' };
  }
}

if (!customElements.get('ha-power-outage-clock')) {
  customElements.define('ha-power-outage-clock', HaHaPowerOutageClockCard);
}

// Editor for configuration: an entity picker (sensors only), so the
// user can pick which queue's sensor this clock shows, e.g. the
// second entry's sensor.ha_power_outage_schedule_2.
class HaHaPowerOutageClockCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass || !this._config) return;
    if (!this._picker) {
      const picker = document.createElement('ha-entity-picker');
      picker.label = 'Сутність';
      picker.includeDomains = ['sensor'];
      // Тільки сенсори цього пакета: за entity_id (sensor.ha_power_outage_schedule,
      // sensor.ha_power_outage_schedule_2, ...) або за атрибутами (на випадок,
      // якщо користувач перейменував сутність). Решта сенсорів, включно
      // з сонцем, у списку не показується.
      picker.entityFilter = (entity) => {
        const id = entity.entity_id || '';
        if (
          id === 'sensor.ha_power_outage_schedule' ||
          id.startsWith('sensor.ha_power_outage_schedule_')
        ) {
          return true;
        }
        const attrs = entity.attributes || {};
        return 'slivers' in attrs && 'data' in attrs;
      };
      picker.addEventListener('value-changed', (ev) => {
        const entity = ev.detail.value;
        if (!entity || entity === this._config.entity) return;
        this._config = { ...this._config, entity };
        this.dispatchEvent(
          new CustomEvent('config-changed', {
            detail: { config: this._config },
            bubbles: true,
            composed: true,
          })
        );
      });
      this.appendChild(picker);
      this._picker = picker;
    }
    this._picker.hass = this._hass;
    this._picker.value = this._config.entity || '';
  }
}

if (!customElements.get('ha-power-outage-clock-editor')) {
  customElements.define('ha-power-outage-clock-editor', HaHaPowerOutageClockCardEditor);
}
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === 'ha-power-outage-clock')) {
  window.customCards.push({
    type: 'ha-power-outage-clock',
    name: 'Power Outage Clock',
    description: 'Clock (round dial) with the power outage schedule for today and tomorrow.',
  });
}
