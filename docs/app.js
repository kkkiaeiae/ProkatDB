/* Жол Серік Прокат – веб-нұсқа.
 * Деректер базасы: rental.db (SQLite) браузерде sql.js арқылы ашылады; триггерлер мен CHECK шектеулері
 * браузерде де дәл сол күйінде орындалады. Бизнес-логика app/services.py функцияларын қайталайды.
 */
'use strict';

let SQL, db, user = null, REPORTS = [];
const STORE = 'zholSerikProkat', DB_VERSION = 'v1';
const TODAY = '2026-10-08';                  // жүйе күні (деректер осы күнге дейін модельденген)
const LATE_FACTOR = 1.5, MIN_AGE = 21, MIN_EXPERIENCE = 2;
const ROLE_KK = { manager: 'менеджер', client: 'клиент' };
const STATUS_CLASS = { 'Брондалған': 'booked', 'Белсенді': 'active', 'Аяқталған': 'done', 'Күші жойылған': 'cancel' };
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------------------
// Көмекші функциялар
// ---------------------------------------------------------------------------
const esc = (v) => String(v ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const money = (v) => (v == null || v === '' ? '' : Math.round(v).toLocaleString('ru-RU').replace(/\s/g, ' ') + ' ₸');
const num = (v) => (v == null || v === '' ? '' : Number(v).toLocaleString('ru-RU', { maximumFractionDigits: 1 }).replace(/\s/g, ' '));
const badge = (s) => `<span class="badge b-${STATUS_CLASS[s] || 'done'}">${esc(s)}</span>`;
const pad = (n) => String(n).padStart(2, '0');
const toDate = (s) => { const [y, m, d] = String(s).slice(0, 10).split('-').map(Number); return Date.UTC(y, m - 1, d); };
const daysBetween = (a, b) => Math.round((toDate(b) - toDate(a)) / 86400000);
const addDays = (s, n) => { const d = new Date(toDate(s) + n * 86400000); return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`; };
function yearsBetween(a, b) {
  const [y1, m1, d1] = a.split('-').map(Number), [y2, m2, d2] = b.split('-').map(Number);
  return y2 - y1 - ((m2 < m1 || (m2 === m1 && d2 < d1)) ? 1 : 0);
}
function nowTime() { const d = new Date(); return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; }

function all(sql, params = {}) {
  const st = db.prepare(sql); st.bind(params); const rows = [];
  while (st.step()) rows.push(st.getAsObject());
  st.free(); return rows;
}
const one = (sql, params) => all(sql, params)[0];
const val = (sql, params) => { const r = one(sql, params); return r ? Object.values(r)[0] : null; };
function run(sql, params = {}) { db.run(sql, params); }
const lastId = () => db.exec('SELECT last_insert_rowid()')[0].values[0][0];

class RentalError extends Error {}

/** services.transaction() аналогы: қате болса ROLLBACK, ДББЖ қатесі түсінікті хабарламаға айналады. */
function transaction(fn) {
  run('BEGIN');
  try { const r = fn(); run('COMMIT'); persist(); return r; }
  catch (e) {
    run('ROLLBACK');
    if (e instanceof RentalError) throw e;
    const t = String(e.message || e);
    if (/UNIQUE constraint/.test(t)) throw new RentalError(`Мұндай мән бұрыннан бар (UNIQUE): ${t.split('failed:')[1] || ''}`.trim());
    if (/CHECK constraint/.test(t)) throw new RentalError(`Деректер шектеуге сай емес (CHECK): ${t.split('failed:')[1] || ''}`.trim());
    if (/FOREIGN KEY/.test(t)) throw new RentalError('FOREIGN KEY: жазбаға басқа кестелер сілтейді немесе сілтеме жоқ.');
    if (/NOT NULL/.test(t)) throw new RentalError(`Міндетті өріс бос (NOT NULL): ${t.split('failed:')[1] || ''}`.trim());
    throw new RentalError(t);   // триггерлердің RAISE(ABORT, …) мәтіні
  }
}

function toast(msg, err = false) {
  const t = $('toast'); t.textContent = msg; t.className = 'toast' + (err ? ' err' : '');
  clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.add('hidden'), err ? 6000 : 3200);
}
function modal(html, wide = false) { $('modalCard').className = 'modal-card' + (wide ? ' wide' : ''); $('modalCard').innerHTML = html; $('modal').classList.remove('hidden'); }
function closeModal() { $('modal').classList.add('hidden'); $('modalCard').innerHTML = ''; }
$('modal').addEventListener('mousedown', (e) => { if (e.target.id === 'modal') closeModal(); });
const guard = (fn) => (...a) => { try { return fn(...a); } catch (e) { toast(e.message, true); return undefined; } };

/** Кесте: cols = [{k, t, num, fmt, html, cls}], rows. Баған тақырыбын басқанда сұрыпталады. */
function grid(el, cols, rows, opt = {}) {
  const state = el._sort || null;
  let data = rows;
  if (state && cols.some((c) => c.k === state.k)) {
    data = [...rows].sort((a, b) => {
      const x = a[state.k], y = b[state.k];
      const r = (typeof x === 'number' && typeof y === 'number') ? x - y : String(x ?? '').localeCompare(String(y ?? ''), 'kk');
      return state.asc ? r : -r;
    });
  }
  el.innerHTML = `<table class="grid" ${opt.id ? `id="${opt.id}"` : ''}><thead><tr>${cols.map((c) =>
    `<th data-k="${esc(c.k)}" class="${state && state.k === c.k ? 'sorted' + (state.asc ? ' asc' : '') : ''}">${esc(c.t)}</th>`).join('')}</tr></thead><tbody>${
    data.map((r, i) => `<tr data-i="${i}" class="${opt.rowClass ? opt.rowClass(r) : ''}">${cols.map((c) => {
      const v = c.fmt ? c.fmt(r[c.k], r) : r[c.k];
      return `<td class="${c.num ? 'num' : ''} ${c.cls ? c.cls(r) : ''}">${c.html ? v : esc(v)}</td>`;
    }).join('')}</tr>`).join('')}</tbody></table>`;
  el.querySelectorAll('th').forEach((th) => th.addEventListener('click', () => {
    const k = th.dataset.k;
    el._sort = el._sort && el._sort.k === k ? { k, asc: !el._sort.asc } : { k, asc: true };
    grid(el, cols, rows, opt);
  }));
  el.querySelectorAll('tbody tr').forEach((tr) => {
    tr.addEventListener('click', () => {
      el.querySelectorAll('tr.sel').forEach((x) => x.classList.remove('sel'));
      tr.classList.add('sel'); if (opt.onSel) opt.onSel(data[+tr.dataset.i]);
    });
    if (opt.onDbl) tr.addEventListener('dblclick', () => opt.onDbl(data[+tr.dataset.i]));
  });
}
const options = (rows, k, t, sel, empty) => (empty !== undefined ? `<option value="">${esc(empty)}</option>` : '') +
  rows.map((r) => `<option value="${esc(r[k])}" ${String(r[k]) === String(sel) ? 'selected' : ''}>${esc(r[t])}</option>`).join('');

// ---------------------------------------------------------------------------
// Деректер базасын жүктеу және браузерде сақтау (IndexedDB)
// ---------------------------------------------------------------------------
function idb() {
  return new Promise((res, rej) => {
    const r = indexedDB.open(STORE, 1);
    r.onupgradeneeded = () => r.result.createObjectStore('files');
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  });
}
async function idbGet() {
  try { const d = await idb(); return await new Promise((res) => { const q = d.transaction('files').objectStore('files').get(DB_VERSION); q.onsuccess = () => res(q.result); q.onerror = () => res(null); }); }
  catch { return null; }
}
async function idbPut(bytes) { try { const d = await idb(); d.transaction('files', 'readwrite').objectStore('files').put(bytes, DB_VERSION); } catch { /* міндетті емес */ } }
async function idbClear() { try { const d = await idb(); d.transaction('files', 'readwrite').objectStore('files').delete(DB_VERSION); } catch { /* */ } }
let persistTimer;
function persist() { clearTimeout(persistTimer); persistTimer = setTimeout(() => idbPut(db.export()), 300); }

async function boot() {
  SQL = await initSqlJs({ locateFile: (f) => `lib/${f}` });
  REPORTS = await (await fetch('reports.json')).json();
  let bytes = await idbGet();
  if (!bytes) bytes = new Uint8Array(await (await fetch('rental.db')).arrayBuffer());
  db = new SQL.Database(bytes);
  run('PRAGMA foreign_keys = ON');
  $('loading').classList.add('hidden');
  let saved = null; try { saved = JSON.parse(sessionStorage.getItem('prokatUser')); } catch { /* */ }
  if (saved && one('SELECT 1 AS x FROM users WHERE user_id = :id', { ':id': saved.user_id })) { user = saved; showMain(); }
  else $('login').classList.remove('hidden');
}

// ---------------------------------------------------------------------------
// Аутентификация: PBKDF2-HMAC-SHA256, 100 000 итерация (db.hash_password сияқты)
// ---------------------------------------------------------------------------
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
const unhex = (h) => new Uint8Array(h.match(/../g).map((x) => parseInt(x, 16)));
async function pbkdf2(password, saltHex) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits']);
  return hex(await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: unhex(saltHex), iterations: 100000 }, key, 256));
}
$('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const u = one('SELECT * FROM users WHERE username = :u', { ':u': $('loginUser').value.trim() });
  const ok = u && (await pbkdf2($('loginPass').value, u.salt)) === u.password_hash;
  if (!ok) { $('loginError').textContent = 'Логин немесе құпиясөз қате.'; return; }
  user = { user_id: u.user_id, username: u.username, role: u.role, client_id: u.client_id, employee_id: u.employee_id };
  try { sessionStorage.setItem('prokatUser', JSON.stringify(user)); } catch { /* */ }
  $('loginError').textContent = ''; $('loginPass').value = '';
  showMain();
});
$('logout').addEventListener('click', () => {
  user = null; try { sessionStorage.removeItem('prokatUser'); } catch { /* */ }
  $('main').classList.add('hidden'); $('login').classList.remove('hidden');
});

// ---------------------------------------------------------------------------
// Бизнес-логика (services.py)
// ---------------------------------------------------------------------------
const AVAILABLE_SQL = `
SELECT c.car_id, c.plate_no, c.brand || ' ' || c.model AS car, c.year, c.transmission,
       c.seats, cc.name AS class_name, cc.daily_rate, cc.deposit, b.name AS branch, c.branch_id
FROM cars c
JOIN car_classes cc ON cc.class_id = c.class_id
JOIN branches b ON b.branch_id = c.branch_id
WHERE c.status IN ('Қолжетімді', 'Жалда')
  AND NOT EXISTS (SELECT 1 FROM rentals r
                  WHERE r.car_id = c.car_id
                    AND r.status IN ('Брондалған', 'Белсенді')
                    AND r.start_date < :end AND r.end_date > :start)
  AND (:class_id IS NULL OR c.class_id = :class_id)
  AND (:branch_id IS NULL OR c.branch_id = :branch_id)
ORDER BY cc.daily_rate, c.brand, c.model`;

function findAvailableCars(start, end, classId = null, branchId = null) {
  if (!start || !end || daysBetween(start, end) < 1) throw new RentalError('Қайтару күні алу күнінен кейін болуы керек.');
  return all(AVAILABLE_SQL, { ':start': start, ':end': end, ':class_id': classId || null, ':branch_id': branchId || null });
}

function quote(carId, start, end, serviceIds = []) {
  const days = daysBetween(start, end);
  if (!(days >= 1)) throw new RentalError('Жалдау мерзімі кемінде 1 тәулік.');
  const car = one('SELECT cc.daily_rate, cc.deposit FROM cars c JOIN car_classes cc ON cc.class_id = c.class_id WHERE c.car_id = :id', { ':id': carId });
  if (!car) throw new RentalError('Көлік табылмады.');
  const lines = serviceIds.map((sid) => {
    const s = one('SELECT * FROM services WHERE service_id = :id', { ':id': sid });
    return { id: s.service_id, name: s.name, price: s.price, qty: s.pricing === 'тәулігіне' ? days : 1 };
  });
  const base = days * car.daily_rate, extras = lines.reduce((a, l) => a + l.price * l.qty, 0);
  return { days, daily_rate: car.daily_rate, base, services: lines, services_total: extras, total: base + extras, deposit: car.deposit };
}

function checkClient(clientId, onDate) {
  const c = one('SELECT * FROM clients WHERE client_id = :id', { ':id': clientId });
  if (!c) throw new RentalError('Клиент табылмады.');
  if (c.is_blacklisted) throw new RentalError('Клиент қара тізімде.');
  if (yearsBetween(c.birth_date, onDate) < MIN_AGE) throw new RentalError(`Клиенттің жасы ${MIN_AGE}-ден кем.`);
  if (yearsBetween(c.license_date, onDate) < MIN_EXPERIENCE) throw new RentalError(`Жүргізу өтілі ${MIN_EXPERIENCE} жылдан кем.`);
  return c;
}

function createBooking(clientId, carId, start, end, pickup, ret, serviceIds = [], employeeId = null) {
  if (start < TODAY) throw new RentalError('Алу күні бүгінгі күннен (08.10.2026) ерте болмауы керек.');
  checkClient(clientId, start);
  const q = quote(carId, start, end, serviceIds);
  return transaction(() => {
    run(`INSERT INTO rentals (client_id, car_id, employee_id, pickup_branch_id, return_branch_id,
                              start_date, end_date, daily_rate, status, created_at)
         VALUES (:cl, :car, :emp, :p, :r, :s, :e, :rate, 'Брондалған', :at)`,
    { ':cl': clientId, ':car': carId, ':emp': employeeId, ':p': pickup, ':r': ret, ':s': start, ':e': end, ':rate': q.daily_rate, ':at': `${TODAY} ${nowTime()}` });
    const id = lastId();
    q.services.forEach((l) => run('INSERT INTO rental_services (rental_id, service_id, quantity, price) VALUES (:r, :s, :q, :p)',
      { ':r': id, ':s': l.id, ':q': l.qty, ':p': l.price }));
    return id;
  });
}

const rental = (id) => { const r = one('SELECT * FROM rentals WHERE rental_id = :id', { ':id': id }); if (!r) throw new RentalError('Шарт табылмады.'); return r; };
const balance = (id) => one('SELECT * FROM v_rental_balance WHERE rental_id = :id', { ':id': id });

function issueCar(id, startMileage) {
  const r = rental(id);
  if (r.status !== 'Брондалған') throw new RentalError('Тек «Брондалған» шарт бойынша көлік беруге болады.');
  const car = one('SELECT mileage, status FROM cars WHERE car_id = :id', { ':id': r.car_id });
  if (car.status !== 'Қолжетімді') throw new RentalError('Көлік қазір беруге дайын емес (алдыңғы шарт жабылмаған).');
  const km = startMileage === '' || startMileage == null ? car.mileage : parseInt(startMileage, 10);
  if (!(km >= car.mileage)) throw new RentalError('Спидометр көрсеткіші көліктің жүрісінен кем болмауы керек.');
  transaction(() => run("UPDATE rentals SET status = 'Белсенді', start_mileage = :km WHERE rental_id = :id", { ':km': km, ':id': id }));
}

function returnCar(id, actualDate, endMileage, damage = 0, note = null) {
  const r = rental(id);
  if (r.status !== 'Белсенді') throw new RentalError('Тек «Белсенді» шарт бойынша көлікті қабылдауға болады.');
  if (!actualDate || actualDate < r.start_date) throw new RentalError('Қайтару күні алу күнінен ерте болмауы керек.');
  const km = parseInt(endMileage, 10);
  if (!(km >= r.start_mileage)) throw new RentalError('Қайтарғандағы спидометр бергендегіден кем болмауы керек.');
  const cls = one('SELECT cc.* FROM cars c JOIN car_classes cc ON cc.class_id = c.class_id WHERE c.car_id = :id', { ':id': r.car_id });
  const pens = [];
  const late = daysBetween(r.end_date, actualDate);
  if (late > 0) pens.push(['Кешіктіру', `${late} тәулікке кешіктірілді`, Math.round(late * r.daily_rate * LATE_FACTOR * 100) / 100]);
  const used = Math.max(daysBetween(r.start_date, actualDate), 1);
  const over = (km - r.start_mileage) - cls.km_limit_day * used;
  if (over > 0) pens.push(['Лимиттен тыс жүріс', `Лимиттен ${over} км артық`, Math.round(over * cls.extra_km_price * 100) / 100]);
  if (Number(damage) > 0) pens.push(['Зақым', note || 'Кузов зақымы', Number(damage)]);
  transaction(() => {
    pens.forEach(([k, d, a]) => run('INSERT INTO penalties (rental_id, kind, description, amount) VALUES (:r, :k, :d, :a)', { ':r': id, ':k': k, ':d': d, ':a': a }));
    run("UPDATE rentals SET actual_return_date = :d, end_mileage = :km, status = 'Аяқталған' WHERE rental_id = :id", { ':d': actualDate, ':km': km, ':id': id });
  });
  return pens;
}

function cancelBooking(id, clientId = null) {
  const r = rental(id);
  if (clientId != null && r.client_id !== clientId) throw new RentalError('Бұл брондау сізге тиесілі емес.');
  if (r.status !== 'Брондалған') throw new RentalError('Тек «Брондалған» күйдегі шарттан бас тартуға болады.');
  const paid = balance(id).paid;
  transaction(() => {
    run("UPDATE rentals SET status = 'Күші жойылған' WHERE rental_id = :id", { ':id': id });
    if (paid > 0) run("INSERT INTO payments (rental_id, paid_at, amount, method, purpose) VALUES (:r, :d, :a, 'Аударым', 'Қайтарым')", { ':r': id, ':d': TODAY, ':a': paid });
  });
  return paid;
}

function addPayment(id, amount, method, purpose) {
  const r = rental(id);
  if (r.status === 'Күші жойылған') throw new RentalError('Күші жойылған шарт бойынша төлем қабылданбайды.');
  const a = Math.round(parseFloat(amount) * 100) / 100;
  if (!(a > 0)) throw new RentalError('Төлем сомасы оң болуы керек.');
  transaction(() => run('INSERT INTO payments (rental_id, paid_at, amount, method, purpose) VALUES (:r, :d, :a, :m, :p)',
    { ':r': id, ':d': TODAY, ':a': a, ':m': method, ':p': purpose }));
}

// ---------------------------------------------------------------------------
// Беттер және рөлдер (7-кесте)
// ---------------------------------------------------------------------------
const PAGES = [
  { id: 'dash', t: '◧ Басқару тақтасы', roles: ['manager'], render: pageDash },
  { id: 'book', t: '＋ Брондау', roles: ['manager'], render: pageBooking },
  { id: 'catalog', t: '▤ Көліктер каталогы', roles: ['client'], render: pageBooking },
  { id: 'rentals', t: '☰ Жалдау шарттары', roles: ['manager'], render: pageRentals },
  { id: 'my', t: '☰ Менің брондарым', roles: ['client'], render: pageMy },
  { id: 'cars', t: '⛟ Көліктер', roles: ['manager'], render: () => pageCrud('cars') },
  { id: 'clients', t: '☺ Клиенттер', roles: ['manager'], render: () => pageCrud('clients') },
  { id: 'refs', t: '▦ Анықтамалықтар', roles: ['manager'], render: pageRefs },
  { id: 'reports', t: '▥ Есептер', roles: ['manager'], render: pageReports },
  { id: 'users', t: '⚿ Пайдаланушылар', roles: ['manager'], render: pageUsers },
  { id: 'profile', t: '◉ Профиль', roles: ['client'], render: pageProfile },
];
let current = null;

function showMain() {
  $('login').classList.add('hidden'); $('main').classList.remove('hidden');
  let name = user.username;
  if (user.role === 'client') { const c = one('SELECT last_name, first_name FROM clients WHERE client_id = :id', { ':id': user.client_id }); if (c) name = `${c.last_name} ${c.first_name}`; }
  else if (user.employee_id) { const e = one('SELECT full_name FROM employees WHERE employee_id = :id', { ':id': user.employee_id }); if (e) name = e.full_name; }
  $('whoami').innerHTML = `<b>${esc(name)}</b><br><span class="muted-l">${esc(user.username)} · ${ROLE_KK[user.role]}</span>`;
  $('sysdate').textContent = 'Жүйе күні: 08.10.2026';
  const pages = PAGES.filter((p) => p.roles.includes(user.role));
  $('nav').innerHTML = pages.map((p) => `<button data-p="${p.id}">${esc(p.t)}</button>`).join('');
  $('nav').querySelectorAll('button').forEach((b) => b.addEventListener('click', () => open(b.dataset.p)));
  open(pages[0].id);
}
function open(id) {
  const p = PAGES.find((x) => x.id === id && x.roles.includes(user.role));
  if (!p) return;
  current = id;
  $('nav').querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.p === id));
  $('page').innerHTML = '';
  p.render();
}
const refresh = () => open(current);

// ---------------------------------------------------------------------------
// Басқару тақтасы
// ---------------------------------------------------------------------------
function pageDash() {
  const k = one(`SELECT (SELECT COUNT(*) FROM cars WHERE status = 'Қолжетімді') AS free,
                        (SELECT COUNT(*) FROM cars WHERE status = 'Жалда') AS busy,
                        (SELECT COUNT(*) FROM rentals WHERE status = 'Брондалған') AS booked,
                        (SELECT SUM(total) FROM v_rental_balance WHERE status <> 'Күші жойылған' AND substr(start_date, 1, 7) = substr(:t, 1, 7)) AS month,
                        (SELECT SUM(balance) FROM v_rental_balance WHERE status = 'Аяқталған' AND balance > 0.5) AS debt`, { ':t': TODAY });
  $('page').innerHTML = `<h2 class="title">Басқару тақтасы</h2>
    <div class="cards">
      <div class="card"><div class="k">Қолжетімді көлік</div><div class="v">${k.free}</div></div>
      <div class="card warn"><div class="k">Жалдағы көлік</div><div class="v">${k.busy}</div></div>
      <div class="card"><div class="k">Алдағы брондаулар</div><div class="v">${k.booked}</div></div>
      <div class="card"><div class="k">Қазан айының түсімі</div><div class="v">${money(k.month)}</div></div>
      <div class="card bad"><div class="k">Клиенттердің қарызы</div><div class="v">${money(k.debt)}</div></div>
    </div>
    <div class="layout cols-main-side">
      <div class="panel"><h3>Айлар бойынша түсім, млн ₸ және шарт саны</h3><div class="chart" id="chart"></div></div>
      <div class="panel"><h3>Жақын үш күндегі операциялар</h3><div class="table-wrap h-420" id="ops"></div>
        <div class="status">Сары – қабылданатын көлік, көк – берілетін көлік. Жолды екі рет басып, шартты ашуға болады.</div></div>
    </div>`;
  const months = all(REPORTS[0].sql, { ':today': TODAY });
  drawChart($('chart'), months);
  const ops = all(`SELECT r.rental_id, CASE r.status WHEN 'Брондалған' THEN 'Беру' ELSE 'Қабылдау' END AS op,
                          c.brand || ' ' || c.model || ' · ' || c.plate_no AS car,
                          cl.last_name || ' ' || cl.first_name AS client,
                          CASE r.status WHEN 'Брондалған' THEN r.start_date ELSE r.end_date END AS d, r.status
                   FROM rentals r JOIN cars c ON c.car_id = r.car_id JOIN clients cl ON cl.client_id = r.client_id
                   WHERE (r.status = 'Брондалған' AND r.start_date <= :t2) OR (r.status = 'Белсенді' AND r.end_date <= :t2)
                   ORDER BY d, op`, { ':t2': addDays(TODAY, 2) });
  grid($('ops'), [{ k: 'rental_id', t: '№', num: true }, { k: 'op', t: 'Амал' }, { k: 'car', t: 'Көлік' }, { k: 'client', t: 'Клиент' }, { k: 'd', t: 'Күні' }],
    ops, { rowClass: (r) => 'st-' + STATUS_CLASS[r.status], onDbl: (r) => showRental(r.rental_id) });
}

function drawChart(el, rows) {
  const W = 760, H = 360, L = 46, B = 34, T = 14, R = 40;
  const max = Math.max(...rows.map((r) => r['Барлығы, ₸'])) / 1e6, maxN = Math.max(...rows.map((r) => r['Шарт']));
  const top = Math.ceil(max / 2) * 2, bw = (W - L - R) / rows.length;
  const y = (v) => H - B - (v / top) * (H - B - T);
  const yn = (v) => H - B - (v / (maxN * 1.15)) * (H - B - T);
  const MON = ['Қаң', 'Ақп', 'Нау', 'Сәу', 'Мам', 'Мау', 'Шіл', 'Там', 'Қыр', 'Қаз', 'Қар', 'Жел'];
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Айлар бойынша түсім">`;
  for (let v = 0; v <= top; v += 2) s += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#e1e7e6"/><text x="${L - 6}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="#5c6b69">${v}</text>`;
  rows.forEach((r, i) => {
    const v = r['Барлығы, ₸'] / 1e6, x = L + i * bw + bw * 0.18;
    s += `<rect x="${x}" y="${y(v)}" width="${bw * 0.64}" height="${H - B - y(v)}" fill="#1f7a74"><title>${r['Ай']}: ${money(r['Барлығы, ₸'])}</title></rect>`;
    s += `<text x="${x + bw * 0.32}" y="${y(v) - 4}" text-anchor="middle" font-size="11" fill="#12403f">${v.toFixed(1).replace('.', ',')}</text>`;
    s += `<text x="${x + bw * 0.32}" y="${H - B + 16}" text-anchor="middle" font-size="11" fill="#5c6b69">${MON[+r['Ай'].slice(5) - 1]}</text>`;
  });
  const pts = rows.map((r, i) => `${L + i * bw + bw / 2},${yn(r['Шарт'])}`).join(' ');
  s += `<polyline points="${pts}" fill="none" stroke="#e8a33d" stroke-width="2.5"/>`;
  rows.forEach((r, i) => { s += `<circle cx="${L + i * bw + bw / 2}" cy="${yn(r['Шарт'])}" r="3.5" fill="#e8a33d"><title>${r['Шарт']} шарт</title></circle>`; });
  s += `<rect x="${L}" y="${H - 12}" width="12" height="9" fill="#1f7a74"/><text x="${L + 16}" y="${H - 4}" font-size="11" fill="#1c2827">Түсім, млн ₸</text>`;
  s += `<line x1="${L + 120}" x2="${L + 138}" y1="${H - 8}" y2="${H - 8}" stroke="#e8a33d" stroke-width="2.5"/><text x="${L + 142}" y="${H - 4}" font-size="11" fill="#1c2827">Шарт саны (қазан – 8 күн)</text>`;
  el.innerHTML = s + '</svg>';
}

// ---------------------------------------------------------------------------
// Брондау беті / клиенттің көліктер каталогы (ортақ BookingPanel)
// ---------------------------------------------------------------------------
function pageBooking() {
  const isClient = user.role === 'client';
  const classes = all('SELECT class_id, name FROM car_classes ORDER BY daily_rate');
  const branches = all('SELECT branch_id, name FROM branches ORDER BY branch_id');
  const services = all('SELECT * FROM services ORDER BY service_id');
  const clients = isClient ? [] : all("SELECT client_id, last_name || ' ' || first_name || CASE is_blacklisted WHEN 1 THEN ' (қара тізім)' ELSE '' END AS name FROM clients ORDER BY last_name");
  $('page').innerHTML = `<h2 class="title">${isClient ? 'Көліктер каталогы' : 'Брондау'}</h2>
    <div class="toolbar">
      <label>Алу күні<input type="date" id="bStart" value="${addDays(TODAY, 2)}" min="${TODAY}"></label>
      <label>Қайтару күні<input type="date" id="bEnd" value="${addDays(TODAY, 5)}" min="${addDays(TODAY, 1)}"></label>
      <label>Класс<select id="bClass">${options(classes, 'class_id', 'name', '', 'Барлық кластар')}</select></label>
      <label>Филиал<select id="bBranch">${options(branches, 'branch_id', 'name', '', 'Барлық филиалдар')}</select></label>
      <button class="primary" id="bSearch">Іздеу</button>
    </div>
    <div class="layout cols-main-side">
      <div><div class="table-wrap h-full" id="bCars"></div><div class="status" id="bStatus"></div></div>
      <div class="panel">
        <h3>Брондау</h3>
        <div class="pick" id="bPick">Көлікті тізімнен таңдаңыз.</div>
        ${isClient ? '' : `<label>Клиент<select id="bClient">${options(clients, 'client_id', 'name', '', '— клиентті таңдаңыз —')}</select></label>`}
        <div class="form-grid">
          <label>Алу филиалы<select id="bPickup">${options(branches, 'branch_id', 'name')}</select></label>
          <label>Қайтару филиалы<select id="bReturn">${options(branches, 'branch_id', 'name')}</select></label>
        </div>
        <div class="svc-list"><b class="small">Қосымша қызметтер</b>${services.map((s) =>
    `<label><input type="checkbox" value="${s.service_id}"> ${esc(s.name)} – ${money(s.price)} ${esc(s.pricing)}</label>`).join('')}</div>
        <div class="quote" id="bQuote"></div>
        <div id="bErr" class="error"></div>
        <button class="accent" id="bConfirm" style="width:100%;padding:10px" disabled>Брондауды растау</button>
      </div>
    </div>`;
  let car = null, cars = [];
  const svcIds = () => [...document.querySelectorAll('.svc-list input:checked')].map((x) => +x.value);
  const recalc = () => {
    $('bErr').textContent = '';
    if (!car) { $('bQuote').innerHTML = ''; $('bConfirm').disabled = true; return; }
    try {
      const q = quote(car.car_id, $('bStart').value, $('bEnd').value, svcIds());
      $('bQuote').innerHTML = `<table>
        <tr><td>${q.days} тәулік × ${money(q.daily_rate)}</td><td class="r">${money(q.base)}</td></tr>
        ${q.services.map((l) => `<tr><td>${esc(l.name)}${l.qty > 1 ? ` × ${l.qty}` : ''}</td><td class="r">${money(l.price * l.qty)}</td></tr>`).join('')}
        <tr class="total"><td>Барлығы</td><td class="r">${money(q.total)}</td></tr>
        <tr><td class="muted">Кепілақы (қайтарылады)</td><td class="r muted">${money(q.deposit)}</td></tr></table>`;
      $('bConfirm').disabled = false;
    } catch (e) { $('bQuote').innerHTML = ''; $('bErr').textContent = e.message; $('bConfirm').disabled = true; }
  };
  const search = () => {
    car = null; $('bPick').textContent = 'Көлікті тізімнен таңдаңыз.'; recalc();
    try {
      cars = findAvailableCars($('bStart').value, $('bEnd').value, $('bClass').value, $('bBranch').value);
      grid($('bCars'), [{ k: 'plate_no', t: 'Нөмірі' }, { k: 'car', t: 'Көлік' }, { k: 'year', t: 'Жылы', num: true }, { k: 'class_name', t: 'Класс' },
        { k: 'transmission', t: 'Беріліс' }, { k: 'seats', t: 'Орын', num: true }, { k: 'daily_rate', t: 'Тәулігіне', num: true, fmt: money }, { k: 'branch', t: 'Тұрған филиалы' }],
      cars, { id: 'carsTable', onSel: (r) => {
        car = r; $('bPick').innerHTML = `<b>${esc(r.car)}</b> · ${esc(r.plate_no)} · ${esc(r.class_name)}<br>Тұрған жері: ${esc(r.branch)}`;
        $('bPickup').value = r.branch_id; if (!$('bReturn').dataset.touched) $('bReturn').value = r.branch_id; recalc();
      } });
      $('bStatus').textContent = `${$('bStart').value} – ${$('bEnd').value} аралығында бос көлік: ${cars.length}. Қатарды басып таңдаңыз.`;
    } catch (e) { $('bCars').innerHTML = ''; $('bStatus').textContent = ''; toast(e.message, true); }
  };
  $('bSearch').addEventListener('click', search);
  $('bStart').addEventListener('change', search); $('bEnd').addEventListener('change', search);
  $('bReturn').addEventListener('change', () => { $('bReturn').dataset.touched = '1'; });
  document.querySelectorAll('.svc-list input').forEach((x) => x.addEventListener('change', recalc));
  $('bConfirm').addEventListener('click', guard(() => {
    const clientId = isClient ? user.client_id : +$('bClient').value;
    if (!clientId) throw new RentalError('Клиентті таңдаңыз.');
    const id = createBooking(clientId, car.car_id, $('bStart').value, $('bEnd').value, +$('bPickup').value, +$('bReturn').value, svcIds(), isClient ? null : user.employee_id);
    toast(`Брондау №${id} жасалды.`);
    showRental(id, () => (isClient ? open('my') : open('rentals')));
  }));
  search();
}

// ---------------------------------------------------------------------------
// Жалдау шарттары
// ---------------------------------------------------------------------------
const RENTAL_SQL = `
SELECT r.rental_id, r.status, r.start_date, r.end_date, r.actual_return_date, r.client_id,
       cl.last_name || ' ' || cl.first_name AS client, cl.phone,
       c.brand || ' ' || c.model AS car, c.plate_no, cc.name AS class_name,
       bp.name AS pickup, br.name AS ret, b.days, b.total, b.paid, b.balance
FROM rentals r
JOIN clients cl ON cl.client_id = r.client_id
JOIN cars c ON c.car_id = r.car_id
JOIN car_classes cc ON cc.class_id = c.class_id
JOIN branches bp ON bp.branch_id = r.pickup_branch_id
JOIN branches br ON br.branch_id = r.return_branch_id
JOIN v_rental_balance b ON b.rental_id = r.rental_id`;

function pageRentals() {
  $('page').innerHTML = `<h2 class="title">Жалдау шарттары</h2>
    <div class="toolbar">
      <label>Күйі<select id="rStatus"><option value="">Барлығы</option><option>Брондалған</option><option selected>Белсенді</option><option>Аяқталған</option><option>Күші жойылған</option><option value="debt">Қарызы бар</option></select></label>
      <label>Алу күні: бастап<input type="date" id="rFrom"></label>
      <label>дейін<input type="date" id="rTo"></label>
      <label>Іздеу<input id="rQ" placeholder="клиент, көлік, нөмір"></label>
      <span class="sep"></span>
      <button id="rIssue">Беру</button><button id="rReturn">Қабылдау</button><button id="rPay">Төлем</button>
      <button id="rCancel" class="danger">Бас тарту</button><button class="primary" id="rInfo">Толығырақ</button>
    </div>
    <div class="table-wrap h-full" id="rTable"></div><div class="status" id="rSt"></div>`;
  let sel = null;
  const load = () => {
    sel = null;
    const st = $('rStatus').value, q = `%${$('rQ').value.trim()}%`;
    const rows = all(`${RENTAL_SQL} WHERE (:st = '' OR r.status = :st OR (:st = 'debt' AND r.status = 'Аяқталған' AND b.balance > 0.5))
        AND (:f = '' OR r.start_date >= :f) AND (:t = '' OR r.start_date <= :t)
        AND (:q = '%%' OR cl.last_name || ' ' || cl.first_name || ' ' || c.brand || ' ' || c.model || ' ' || c.plate_no LIKE :q)
        ORDER BY r.start_date DESC, r.rental_id DESC`, { ':st': st, ':f': $('rFrom').value, ':t': $('rTo').value, ':q': q });
    grid($('rTable'), [{ k: 'rental_id', t: '№', num: true }, { k: 'status', t: 'Күйі' }, { k: 'client', t: 'Клиент' }, { k: 'car', t: 'Көлік' }, { k: 'plate_no', t: 'Нөмірі' },
      { k: 'start_date', t: 'Алу' }, { k: 'end_date', t: 'Қайтару' }, { k: 'days', t: 'Тәулік', num: true },
      { k: 'total', t: 'Сомасы', num: true, fmt: money }, { k: 'paid', t: 'Төленді', num: true, fmt: money }, { k: 'balance', t: 'Қалдығы', num: true, fmt: money, cls: (r) => (r.balance > 0.5 ? 'bad' : '') }],
    rows, { id: 'rentalsTable', rowClass: (r) => 'st-' + STATUS_CLASS[r.status], onSel: (r) => { sel = r; }, onDbl: (r) => showRental(r.rental_id, load) });
    const sum = rows.reduce((a, r) => a + (r.total || 0), 0), debt = rows.reduce((a, r) => a + (r.balance > 0.5 ? r.balance : 0), 0);
    $('rSt').textContent = `Шарт: ${rows.length} · сомасы ${money(sum)} · қарыз ${money(debt)}. Көк – брондалған, сары – белсенді, сұр – күші жойылған.`;
  };
  ['rStatus', 'rFrom', 'rTo'].forEach((x) => $(x).addEventListener('change', load));
  $('rQ').addEventListener('input', load);
  const need = () => { if (!sel) throw new RentalError('Алдымен шартты таңдаңыз.'); return sel; };
  $('rInfo').addEventListener('click', guard(() => showRental(need().rental_id, load)));
  $('rIssue').addEventListener('click', guard(() => issueDialog(need().rental_id, load)));
  $('rReturn').addEventListener('click', guard(() => returnDialog(need().rental_id, load)));
  $('rPay').addEventListener('click', guard(() => payDialog(need().rental_id, load)));
  $('rCancel').addEventListener('click', guard(() => cancelDialog(need().rental_id, load)));
  load();
}

function issueDialog(id, done) {
  const r = rental(id);
  if (r.status !== 'Брондалған') throw new RentalError('Тек «Брондалған» шарт бойынша көлік беруге болады.');
  const c = one('SELECT brand, model, plate_no, mileage FROM cars WHERE car_id = :id', { ':id': r.car_id });
  modal(`<h2>Көлікті беру · шарт №${id}</h2>
    <div class="kv"><div>Көлік</div><div>${esc(c.brand)} ${esc(c.model)} · ${esc(c.plate_no)}</div><div>Кезең</div><div>${r.start_date} – ${r.end_date}</div></div>
    <label>Бастапқы спидометр, км<input id="iKm" type="number" value="${c.mileage}" min="${c.mileage}"></label>
    <div id="mErr" class="error"></div>
    <div class="buttons"><button onclick="closeModal()">Болдырмау</button><button class="primary" id="mOk">Беру</button></div>`);
  $('mOk').addEventListener('click', () => {
    try { issueCar(id, $('iKm').value); closeModal(); toast(`Көлік берілді (шарт №${id}).`); done && done(); } catch (e) { $('mErr').textContent = e.message; }
  });
}

function returnDialog(id, done) {
  const r = rental(id);
  if (r.status !== 'Белсенді') throw new RentalError('Тек «Белсенді» шарт бойынша көлікті қабылдауға болады.');
  const c = one('SELECT c.brand, c.model, c.plate_no, cc.km_limit_day, cc.extra_km_price FROM cars c JOIN car_classes cc ON cc.class_id = c.class_id WHERE c.car_id = :id', { ':id': r.car_id });
  modal(`<h2>Көлікті қабылдау · шарт №${id}</h2>
    <div class="kv"><div>Көлік</div><div>${esc(c.brand)} ${esc(c.model)} · ${esc(c.plate_no)}</div>
      <div>Кезең</div><div>${r.start_date} – ${r.end_date} (${money(r.daily_rate)} / тәулік)</div>
      <div>Берілгендегі спидометр</div><div>${num(r.start_mileage)} км</div>
      <div>Жүріс лимиті</div><div>${c.km_limit_day} км / тәулік, артық км – ${money(c.extra_km_price)}</div></div>
    <div class="form-grid">
      <label>Нақты қайтару күні<input id="tDate" type="date" value="${TODAY < r.start_date ? r.start_date : TODAY}"></label>
      <label>Спидометр, км<input id="tKm" type="number" value="${r.start_mileage + 250 * Math.max(1, daysBetween(r.start_date, TODAY))}"></label>
      <label>Зақым құны, ₸<input id="tDmg" type="number" value="0" min="0"></label>
      <label>Зақым сипаттамасы<input id="tNote" placeholder="мысалы: артқы бампер"></label>
    </div>
    <div class="pick" id="tPrev"></div>
    <div id="mErr" class="error"></div>
    <div class="buttons"><button onclick="closeModal()">Болдырмау</button><button class="primary" id="mOk">Қабылдау</button></div>`);
  const prev = () => {
    const late = daysBetween(r.end_date, $('tDate').value), used = Math.max(daysBetween(r.start_date, $('tDate').value), 1);
    const over = (+$('tKm').value - r.start_mileage) - c.km_limit_day * used;
    $('tPrev').innerHTML = `Кешіктіру: <b>${late > 0 ? `${late} тәулік → ${money(late * r.daily_rate * LATE_FACTOR)}` : 'жоқ'}</b><br>
      Лимиттен тыс жүріс: <b>${over > 0 ? `${over} км → ${money(over * c.extra_km_price)}` : 'жоқ'}</b>`;
  };
  ['tDate', 'tKm'].forEach((x) => $(x).addEventListener('input', prev)); prev();
  $('mOk').addEventListener('click', () => {
    try {
      const pens = returnCar(id, $('tDate').value, $('tKm').value, $('tDmg').value, $('tNote').value.trim() || null);
      closeModal(); toast(pens.length ? `Көлік қабылданды. Айыппұл: ${pens.map((p) => `${p[0]} ${money(p[2])}`).join(', ')}` : 'Көлік қабылданды, айыппұл жоқ.');
      showRental(id, done);
    } catch (e) { $('mErr').textContent = e.message; }
  });
}

function payDialog(id, done) {
  const b = balance(id);
  if (b.status === 'Күші жойылған') throw new RentalError('Күші жойылған шарт бойынша төлем қабылданбайды.');
  modal(`<h2>Төлем қабылдау · шарт №${id}</h2>
    <div class="kv"><div>Сомасы</div><div>${money(b.total)}</div><div>Төленді</div><div>${money(b.paid)}</div><div>Қалдығы</div><div><b>${money(b.balance)}</b></div></div>
    <div class="form-grid">
      <label>Сомасы, ₸<input id="pAmt" type="number" value="${Math.max(0, Math.round(b.balance))}" min="1"></label>
      <label>Тәсілі<select id="pMethod"><option>Карта</option><option>Қолма-қол</option><option>Аударым</option></select></label>
      <label>Мақсаты<select id="pPurpose">${['Қорытынды төлем', 'Алдын ала төлем', 'Айыппұл'].map((x) => `<option ${b.status === 'Брондалған' && x === 'Алдын ала төлем' ? 'selected' : ''}>${x}</option>`).join('')}</select></label>
    </div>
    <div id="mErr" class="error"></div>
    <div class="buttons"><button onclick="closeModal()">Болдырмау</button><button class="primary" id="mOk">Қабылдау</button></div>`);
  $('mOk').addEventListener('click', () => {
    try { addPayment(id, $('pAmt').value, $('pMethod').value, $('pPurpose').value); closeModal(); toast('Төлем тіркелді.'); done && done(); } catch (e) { $('mErr').textContent = e.message; }
  });
}

function cancelDialog(id, done, clientId = null) {
  const r = rental(id);
  if (r.status !== 'Брондалған') throw new RentalError('Тек «Брондалған» күйдегі шарттан бас тартуға болады.');
  const b = balance(id);
  modal(`<h2>Брондаудан бас тарту · шарт №${id}</h2>
    <p>${r.start_date} – ${r.end_date} аралығындағы брондаудың күші жойылады.${b.paid > 0 ? ` Алдын ала төленген <b>${money(b.paid)}</b> клиентке қайтарылады.` : ''}</p>
    <div id="mErr" class="error"></div>
    <div class="buttons"><button onclick="closeModal()">Жоқ</button><button class="primary" id="mOk">Иә, бас тарту</button></div>`);
  $('mOk').addEventListener('click', () => {
    try { const paid = cancelBooking(id, clientId); closeModal(); toast(paid > 0 ? `Брондау болдырылмады, ${money(paid)} қайтарылды.` : 'Брондау болдырылмады.'); done && done(); } catch (e) { $('mErr').textContent = e.message; }
  });
}

function showRental(id, done) {
  const r = one(`${RENTAL_SQL} WHERE r.rental_id = :id`, { ':id': id });
  const x = rental(id);
  if (user.role === 'client' && r.client_id !== user.client_id) return;
  const svc = all('SELECT s.name, rs.quantity, rs.price, rs.quantity * rs.price AS amount FROM rental_services rs JOIN services s ON s.service_id = rs.service_id WHERE rs.rental_id = :id', { ':id': id });
  const pen = all('SELECT kind, description, amount FROM penalties WHERE rental_id = :id', { ':id': id });
  const pay = all('SELECT paid_at, purpose, method, amount FROM payments WHERE rental_id = :id ORDER BY payment_id', { ':id': id });
  const list = (rows, f) => (rows.length ? `<table class="grid">${rows.map(f).join('')}</table>` : '<div class="muted small">жоқ</div>');
  modal(`<h2>Шарт №${id} ${badge(r.status)}</h2>
    <div class="kv">
      <div>Клиент</div><div>${esc(r.client)} · ${esc(r.phone)}</div>
      <div>Көлік</div><div>${esc(r.car)} · ${esc(r.plate_no)} · ${esc(r.class_name)}</div>
      <div>Кезең</div><div>${r.start_date} – ${r.end_date} (${r.days} тәулік × ${money(x.daily_rate)})${r.actual_return_date ? `, нақты қайтарылды: ${r.actual_return_date}` : ''}</div>
      <div>Филиалдар</div><div>${esc(r.pickup)} → ${esc(r.ret)}</div>
      <div>Спидометр</div><div>${x.start_mileage != null ? num(x.start_mileage) + ' км' : '—'}${x.end_mileage != null ? ' → ' + num(x.end_mileage) + ' км' : ''}</div>
    </div>
    <h3>Қосымша қызметтер</h3>${list(svc, (s) => `<tr><td>${esc(s.name)}</td><td class="num">${s.quantity} × ${money(s.price)}</td><td class="num">${money(s.amount)}</td></tr>`)}
    <h3>Айыппұлдар</h3>${list(pen, (p) => `<tr><td>${esc(p.kind)}</td><td>${esc(p.description)}</td><td class="num">${money(p.amount)}</td></tr>`)}
    <h3>Төлемдер</h3>${list(pay, (p) => `<tr><td>${p.paid_at}</td><td>${esc(p.purpose)}</td><td>${esc(p.method)}</td><td class="num">${p.purpose === 'Қайтарым' ? '−' : ''}${money(p.amount)}</td></tr>`)}
    <div class="kv" style="margin-top:10px"><div>Жалпы сома</div><div><b>${money(r.total)}</b></div><div>Төленді</div><div>${money(r.paid)}</div>
      <div>Қалдығы</div><div class="${r.balance > 0.5 ? 'bad' : ''}"><b>${money(r.balance)}</b></div></div>
    <div class="buttons"><button class="primary" id="mClose">Жабу</button></div>`, true);
  $('mClose').addEventListener('click', () => { closeModal(); done && done(); });
}

// ---------------------------------------------------------------------------
// Клиенттің беттері
// ---------------------------------------------------------------------------
function pageMy() {
  $('page').innerHTML = `<h2 class="title">Менің брондарым</h2>
    <div class="toolbar"><button class="primary" id="myInfo">Толығырақ</button><button class="danger" id="myCancel">Брондаудан бас тарту</button></div>
    <div class="table-wrap h-full" id="myWrap"></div><div class="status" id="mySt"></div>`;
  let sel = null;
  const load = () => {
    sel = null;
    const rows = all(`${RENTAL_SQL} WHERE r.client_id = :c ORDER BY r.start_date DESC`, { ':c': user.client_id });
    grid($('myWrap'), [{ k: 'rental_id', t: '№', num: true }, { k: 'status', t: 'Күйі' }, { k: 'car', t: 'Көлік' }, { k: 'class_name', t: 'Класс' },
      { k: 'start_date', t: 'Алу' }, { k: 'end_date', t: 'Қайтару' }, { k: 'pickup', t: 'Алу филиалы' },
      { k: 'total', t: 'Сомасы', num: true, fmt: money }, { k: 'paid', t: 'Төленді', num: true, fmt: money }, { k: 'balance', t: 'Қалдығы', num: true, fmt: money }],
    rows, { id: 'myTable', rowClass: (r) => 'st-' + STATUS_CLASS[r.status], onSel: (r) => { sel = r; }, onDbl: (r) => showRental(r.rental_id, load) });
    $('mySt').textContent = `Барлығы ${rows.length} шарт. Тек «Брондалған» күйдегі шарттан бас тартуға болады.`;
  };
  const need = () => { if (!sel) throw new RentalError('Алдымен шартты таңдаңыз.'); return sel; };
  $('myInfo').addEventListener('click', guard(() => showRental(need().rental_id, load)));
  $('myCancel').addEventListener('click', guard(() => cancelDialog(need().rental_id, load, user.client_id)));
  load();
}

function pageProfile() {
  const c = one('SELECT * FROM clients WHERE client_id = :id', { ':id': user.client_id });
  const s = one(`SELECT COUNT(*) AS n, SUM(CASE WHEN status = 'Аяқталған' THEN 1 ELSE 0 END) AS done,
                        SUM(CASE WHEN status <> 'Күші жойылған' THEN days ELSE 0 END) AS days,
                        SUM(total) AS total, SUM(CASE WHEN balance > 0.5 THEN balance ELSE 0 END) AS debt,
                        MAX(start_date) AS last FROM v_rental_balance WHERE client_id = :id`, { ':id': user.client_id });
  const fav = one(`SELECT cc.name, COUNT(*) AS n FROM rentals r JOIN cars x ON x.car_id = r.car_id JOIN car_classes cc ON cc.class_id = x.class_id
                   WHERE r.client_id = :id AND r.status <> 'Күші жойылған' GROUP BY cc.class_id ORDER BY n DESC LIMIT 1`, { ':id': user.client_id });
  $('page').innerHTML = `<h2 class="title">Профиль</h2>
    <div class="cards">
      <div class="card"><div class="k">Барлық шарт</div><div class="v">${s.n}</div></div>
      <div class="card"><div class="k">Аяқталған</div><div class="v">${s.done || 0}</div></div>
      <div class="card"><div class="k">Жалдаған тәулік</div><div class="v">${s.days || 0}</div></div>
      <div class="card"><div class="k">Жалпы сома</div><div class="v">${money(s.total)}</div></div>
      <div class="card ${s.debt > 0.5 ? 'bad' : ''}"><div class="k">Қарыз</div><div class="v">${money(s.debt)}</div></div>
    </div>
    <div class="layout cols-2">
      <div class="panel"><h3>Жеке деректер</h3><div class="kv">
        <div>Аты-жөні</div><div>${esc(c.last_name)} ${esc(c.first_name)}</div>
        <div>ЖСН</div><div>${esc(c.iin)}</div><div>Туған күні</div><div>${c.birth_date}</div>
        <div>Телефон</div><div>${esc(c.phone)}</div><div>Email</div><div>${esc(c.email)}</div>
        <div>Жүргізуші куәлігі</div><div>${esc(c.license_no)}, ${c.license_date} бастап</div>
        <div>Тіркелген күні</div><div>${c.registered_at}</div></div></div>
      <div class="panel"><h3>Жалдау статистикасы</h3><div class="kv">
        <div>Соңғы жалдау</div><div>${s.last || '—'}</div>
        <div>Жиі таңдайтын класс</div><div>${fav ? `${esc(fav.name)} (${fav.n} рет)` : '—'}</div>
        <div>Жүргізу өтілі</div><div>${yearsBetween(c.license_date, TODAY)} жыл</div></div>
        <p class="muted small">Жеке деректерді өзгерту үшін прокат менеджеріне хабарласыңыз.</p></div>
    </div>`;
}

// ---------------------------------------------------------------------------
// CRUD беттері: көліктер, клиенттер және анықтамалықтар (ортақ CrudPage)
// ---------------------------------------------------------------------------
const CRUD = {
  cars: {
    title: 'Көліктер', table: 'cars', key: 'car_id',
    sql: `SELECT c.*, cc.name AS class_name, b.name AS branch_name FROM cars c JOIN car_classes cc ON cc.class_id = c.class_id
          JOIN branches b ON b.branch_id = c.branch_id ORDER BY c.class_id, c.plate_no`,
    cols: [{ k: 'plate_no', t: 'Нөмірі' }, { k: 'brand', t: 'Маркасы' }, { k: 'model', t: 'Моделі' }, { k: 'year', t: 'Жылы', num: true },
      { k: 'color', t: 'Түсі' }, { k: 'transmission', t: 'Беріліс' }, { k: 'seats', t: 'Орын', num: true }, { k: 'mileage', t: 'Жүрісі, км', num: true, fmt: num },
      { k: 'class_name', t: 'Класс' }, { k: 'branch_name', t: 'Филиал' }, { k: 'status', t: 'Күйі' }],
    fields: () => [['plate_no', 'Нөмірі'], ['brand', 'Маркасы'], ['model', 'Моделі'], ['year', 'Жылы', 'number'], ['color', 'Түсі'],
      ['transmission', 'Беріліс қорабы', ['Автомат', 'Механика']], ['seats', 'Орын саны', 'number'], ['mileage', 'Жүрісі, км', 'number'],
      ['status', 'Күйі', ['Қолжетімді', 'Жалда', 'Техникалық қызметте', 'Есептен шығарылған']],
      ['class_id', 'Класс', all('SELECT class_id AS v, name AS t FROM car_classes')], ['branch_id', 'Филиал', all('SELECT branch_id AS v, name AS t FROM branches')]],
  },
  clients: {
    title: 'Клиенттер', table: 'clients', key: 'client_id',
    sql: `SELECT cl.*, (SELECT COUNT(*) FROM rentals r WHERE r.client_id = cl.client_id) AS rentals,
                 (SELECT COALESCE(SUM(balance), 0) FROM v_rental_balance b WHERE b.client_id = cl.client_id AND b.balance > 0.5 AND b.status = 'Аяқталған') AS debt
          FROM clients cl ORDER BY cl.last_name, cl.first_name`,
    cols: [{ k: 'last_name', t: 'Тегі' }, { k: 'first_name', t: 'Аты' }, { k: 'iin', t: 'ЖСН' }, { k: 'birth_date', t: 'Туған күні' }, { k: 'phone', t: 'Телефон' },
      { k: 'email', t: 'Email' }, { k: 'license_no', t: 'Куәлік' }, { k: 'rentals', t: 'Шарт', num: true }, { k: 'debt', t: 'Қарыз', num: true, fmt: money },
      { k: 'is_blacklisted', t: 'Қара тізім', fmt: (v) => (v ? 'иә' : '') }],
    rowClass: (r) => (r.is_blacklisted ? 'black' : ''),
    fields: () => [['last_name', 'Тегі'], ['first_name', 'Аты'], ['iin', 'ЖСН (12 цифр)'], ['birth_date', 'Туған күні', 'date'], ['phone', 'Телефон'],
      ['email', 'Email', 'email'], ['license_no', 'Жүргізуші куәлігі'], ['license_date', 'Куәлік берілген күн', 'date']],
    extra: [{ t: 'Қара тізім', fn: (r, done) => {
      transaction(() => run('UPDATE clients SET is_blacklisted = 1 - is_blacklisted WHERE client_id = :id', { ':id': r.client_id }));
      toast(r.is_blacklisted ? 'Клиент қара тізімнен шығарылды.' : 'Клиент қара тізімге енгізілді.'); done();
    } }],
  },
  branches: {
    title: 'Филиалдар', table: 'branches', key: 'branch_id',
    sql: 'SELECT b.*, (SELECT COUNT(*) FROM cars c WHERE c.branch_id = b.branch_id) AS cars FROM branches b ORDER BY branch_id',
    cols: [{ k: 'branch_id', t: '№', num: true }, { k: 'name', t: 'Атауы' }, { k: 'city', t: 'Қаласы' }, { k: 'address', t: 'Мекенжайы' }, { k: 'phone', t: 'Телефон' }, { k: 'cars', t: 'Қазір көлік', num: true }],
    fields: () => [['name', 'Атауы'], ['city', 'Қаласы'], ['address', 'Мекенжайы'], ['phone', 'Телефон']],
  },
  car_classes: {
    title: 'Кластар және тарифтер', table: 'car_classes', key: 'class_id',
    sql: 'SELECT * FROM car_classes ORDER BY daily_rate',
    cols: [{ k: 'name', t: 'Класс' }, { k: 'daily_rate', t: 'Тариф, ₸/тәулік', num: true, fmt: money }, { k: 'deposit', t: 'Кепілақы', num: true, fmt: money },
      { k: 'km_limit_day', t: 'Км лимиті / тәулік', num: true }, { k: 'extra_km_price', t: 'Артық км бағасы', num: true, fmt: money }],
    fields: () => [['name', 'Атауы'], ['daily_rate', 'Тәуліктік тариф, ₸', 'number'], ['deposit', 'Кепілақы, ₸', 'number'],
      ['km_limit_day', 'Тәуліктік км лимиті', 'number'], ['extra_km_price', 'Артық км бағасы, ₸', 'number']],
  },
  services: {
    title: 'Қосымша қызметтер', table: 'services', key: 'service_id',
    sql: 'SELECT * FROM services ORDER BY service_id',
    cols: [{ k: 'service_id', t: '№', num: true }, { k: 'name', t: 'Атауы' }, { k: 'price', t: 'Бағасы', num: true, fmt: money }, { k: 'pricing', t: 'Есептеу тәсілі' }],
    fields: () => [['name', 'Атауы'], ['price', 'Бағасы, ₸', 'number'], ['pricing', 'Есептеу тәсілі', ['тәулігіне', 'бір рет']]],
  },
  employees: {
    title: 'Қызметкерлер', table: 'employees', key: 'employee_id',
    sql: 'SELECT e.*, b.name AS branch_name FROM employees e JOIN branches b ON b.branch_id = e.branch_id ORDER BY employee_id',
    cols: [{ k: 'employee_id', t: '№', num: true }, { k: 'full_name', t: 'Аты-жөні' }, { k: 'position', t: 'Лауазымы' }, { k: 'phone', t: 'Телефон' }, { k: 'branch_name', t: 'Филиал' }],
    fields: () => [['full_name', 'Аты-жөні'], ['position', 'Лауазымы'], ['phone', 'Телефон'], ['branch_id', 'Филиал', all('SELECT branch_id AS v, name AS t FROM branches')]],
  },
};

function crudPanel(el, key) {
  const cfg = CRUD[key];
  el.innerHTML = `<div class="toolbar"><label>Іздеу<input class="cq" placeholder="мәтін бойынша"></label><span class="sep"></span>
      <button class="primary c-add">Қосу</button><button class="c-edit">Өңдеу</button><button class="danger c-del">Жою</button>
      ${(cfg.extra || []).map((x, i) => `<button class="c-x" data-i="${i}">${esc(x.t)}</button>`).join('')}</div>
    <div class="table-wrap h-full c-tbl"></div><div class="status c-st"></div>`;
  let sel = null;
  const load = () => {
    sel = null;
    const q = el.querySelector('.cq').value.trim().toLowerCase();
    const rows = all(cfg.sql).filter((r) => !q || Object.values(r).join(' ').toLowerCase().includes(q));
    grid(el.querySelector('.c-tbl'), cfg.cols, rows, { rowClass: cfg.rowClass, onSel: (r) => { sel = r; }, onDbl: (r) => form(r) });
    el.querySelector('.c-st').textContent = `${cfg.title}: ${rows.length} жазба. Жолды екі рет басып өңдеуге болады.`;
  };
  const form = (row) => {
    const fields = cfg.fields();
    modal(`<h2>${esc(cfg.title)}: ${row ? 'өңдеу' : 'жаңа жазба'}</h2><div class="form-grid">${fields.map(([k, t, type]) => {
      const v = row ? row[k] ?? '' : '';
      if (Array.isArray(type)) {
        const opts = type.map((o) => (typeof o === 'object' ? o : { v: o, t: o }));
        return `<label>${esc(t)}<select data-k="${k}">${opts.map((o) => `<option value="${esc(o.v)}" ${String(o.v) === String(v) ? 'selected' : ''}>${esc(o.t)}</option>`).join('')}</select></label>`;
      }
      return `<label>${esc(t)}<input data-k="${k}" type="${type || 'text'}" value="${esc(v)}"></label>`;
    }).join('')}</div><div id="mErr" class="error"></div>
    <div class="buttons"><button onclick="closeModal()">Болдырмау</button><button class="primary" id="mOk">Сақтау</button></div>`);
    $('mOk').addEventListener('click', () => {
      const data = {};
      $('modalCard').querySelectorAll('[data-k]').forEach((x) => {
        const v = x.value.trim();
        data[x.dataset.k] = v === '' ? null : (x.type === 'number' || /_id$/.test(x.dataset.k) ? Number(v) : v);
      });
      try {
        const ks = Object.keys(data), p = Object.fromEntries(ks.map((k) => [':' + k, data[k]]));
        transaction(() => {
          if (row) run(`UPDATE ${cfg.table} SET ${ks.map((k) => `${k} = :${k}`).join(', ')} WHERE ${cfg.key} = :__id`, { ...p, ':__id': row[cfg.key] });
          else run(`INSERT INTO ${cfg.table} (${ks.join(', ')}) VALUES (${ks.map((k) => ':' + k).join(', ')})`, p);
        });
        closeModal(); toast('Сақталды.'); load();
      } catch (e) { $('mErr').textContent = e.message; }
    });
  };
  const need = () => { if (!sel) throw new RentalError('Алдымен жазбаны таңдаңыз.'); return sel; };
  el.querySelector('.cq').addEventListener('input', load);
  el.querySelector('.c-add').addEventListener('click', () => form(null));
  el.querySelector('.c-edit').addEventListener('click', guard(() => form(need())));
  el.querySelector('.c-del').addEventListener('click', guard(() => {
    const r = need();
    transaction(() => run(`DELETE FROM ${cfg.table} WHERE ${cfg.key} = :id`, { ':id': r[cfg.key] }));
    toast('Жазба жойылды.'); load();
  }));
  el.querySelectorAll('.c-x').forEach((b) => b.addEventListener('click', guard(() => cfg.extra[+b.dataset.i].fn(need(), load))));
  load();
}

function pageCrud(key) {
  $('page').innerHTML = `<h2 class="title">${esc(CRUD[key].title)}</h2><div id="crud"></div>`;
  crudPanel($('crud'), key);
}

function pageRefs() {
  const tabs = ['branches', 'car_classes', 'services', 'employees'];
  $('page').innerHTML = `<h2 class="title">Анықтамалықтар</h2><div class="subtabs">${tabs.map((t) => `<button data-t="${t}">${esc(CRUD[t].title)}</button>`).join('')}</div><div id="crud"></div>`;
  const show = (t) => {
    document.querySelectorAll('.subtabs button').forEach((b) => b.classList.toggle('active', b.dataset.t === t));
    crudPanel($('crud'), t);
  };
  document.querySelectorAll('.subtabs button').forEach((b) => b.addEventListener('click', () => show(b.dataset.t)));
  show(tabs[0]);
}

// ---------------------------------------------------------------------------
// Есептер және CSV экспорт
// ---------------------------------------------------------------------------
let reportIdx = 2;
function pageReports() {
  $('page').innerHTML = `<h2 class="title">Есептер</h2>
    <div class="toolbar"><label>Есеп<select id="repSel">${REPORTS.map((r, i) => `<option value="${i}" ${i === reportIdx ? 'selected' : ''}>${i + 1}. ${esc(r.name)}</option>`).join('')}</select></label>
      <label>Күнге дейін<input type="date" id="repDate" value="${TODAY}"></label><span class="sep"></span><button id="repCsv">CSV экспорт</button></div>
    <div class="table-wrap h-full" id="repTable"></div><div class="status" id="repSt"></div>`;
  let cols = [], rows = [];
  const load = () => {
    reportIdx = +$('repSel').value;
    rows = all(REPORTS[reportIdx].sql, { ':today': $('repDate').value || TODAY });
    cols = rows.length ? Object.keys(rows[0]) : [];
    grid($('repTable'), cols.map((k) => ({ k, t: k, num: typeof rows[0][k] === 'number',
      fmt: (v) => (typeof v === 'number' ? (/₸/.test(k) ? num(Math.round(v)) : num(v)) : v) })), rows,
    { rowClass: (r) => (r['Қарыз, ₸'] > 0 ? 'debt' : '') });
    $('repSt').textContent = `${rows.length} жол. Деректер: 2026-01-05 – ${$('repDate').value || TODAY}.`;
  };
  $('repSel').addEventListener('change', load); $('repDate').addEventListener('change', load);
  $('repCsv').addEventListener('click', () => {
    const q = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const csv = '﻿' + [cols.map(q).join(';'), ...rows.map((r) => cols.map((k) => q(r[k])).join(';'))].join('\r\n');
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    a.download = `${REPORTS[reportIdx].name}.csv`; a.click(); URL.revokeObjectURL(a.href);
  });
  load();
}

// ---------------------------------------------------------------------------
// Пайдаланушылар және резервтік көшірме
// ---------------------------------------------------------------------------
function pageUsers() {
  $('page').innerHTML = `<h2 class="title">Пайдаланушылар және резервтік көшірме</h2>
    <div class="layout cols-main-side">
      <div><div class="toolbar"><button class="primary" id="uAdd">Жаңа пайдаланушы</button><button class="danger" id="uDel">Жою</button></div>
        <div class="table-wrap h-300" id="uTable"></div>
        <p class="muted small">Құпиясөздер ашық сақталмайды: PBKDF2-HMAC-SHA256, 100 000 итерация, 16 байттық кездейсоқ тұз.</p></div>
      <div class="panel"><h3>Деректер базасы</h3>
        <div class="kv" id="dbInfo"></div>
        <button class="primary" id="uBackup" style="width:100%">Тексеріп, резервтік көшірме жүктеу</button>
        <p class="muted small">Алдымен PRAGMA integrity_check және foreign_key_check орындалады, содан кейін rental.db файлы жүктеледі.</p>
        <button id="uReset" class="danger" style="width:100%;margin-top:8px">Демо деректерді бастапқы күйге қайтару</button></div>
    </div>`;
  let sel = null;
  const load = () => {
    sel = null;
    const rows = all(`SELECT u.user_id, u.username, u.role, COALESCE(cl.last_name || ' ' || cl.first_name, e.full_name, '') AS person, substr(u.password_hash, 1, 16) || '…' AS hash
                      FROM users u LEFT JOIN clients cl ON cl.client_id = u.client_id LEFT JOIN employees e ON e.employee_id = u.employee_id ORDER BY u.user_id`);
    grid($('uTable'), [{ k: 'user_id', t: '№', num: true }, { k: 'username', t: 'Логин' }, { k: 'role', t: 'Рөлі', fmt: (v) => ROLE_KK[v] }, { k: 'person', t: 'Кім' }, { k: 'hash', t: 'Хэш (басы)' }],
      rows, { onSel: (r) => { sel = r; } });
    const c = one(`SELECT (SELECT COUNT(*) FROM rentals) AS r, (SELECT COUNT(*) FROM payments) AS p, (SELECT COUNT(*) FROM clients) AS c,
                          (SELECT COUNT(*) FROM sqlite_master WHERE type = 'table') AS t, (SELECT COUNT(*) FROM sqlite_master WHERE type = 'trigger') AS tr`);
    $('dbInfo').innerHTML = `<div>Кестелер</div><div>${c.t}</div><div>Триггерлер</div><div>${c.tr}</div><div>Клиенттер</div><div>${c.c}</div><div>Шарттар</div><div>${c.r}</div><div>Төлемдер</div><div>${c.p}</div>`;
  };
  $('uAdd').addEventListener('click', () => {
    const clients = all("SELECT client_id, last_name || ' ' || first_name AS name FROM clients WHERE client_id NOT IN (SELECT client_id FROM users WHERE client_id IS NOT NULL) ORDER BY last_name");
    const emps = all('SELECT employee_id, full_name FROM employees');
    modal(`<h2>Жаңа пайдаланушы</h2><div class="form-grid">
      <label>Логин<input id="nUser"></label><label>Құпиясөз<input id="nPass" type="password"></label>
      <label>Рөлі<select id="nRole"><option value="manager">менеджер</option><option value="client">клиент</option></select></label>
      <label id="nEmpL">Қызметкер<select id="nEmp">${options(emps, 'employee_id', 'full_name')}</select></label>
      <label id="nCliL" class="hidden">Клиент<select id="nCli">${options(clients, 'client_id', 'name')}</select></label></div>
      <div id="mErr" class="error"></div><div class="buttons"><button onclick="closeModal()">Болдырмау</button><button class="primary" id="mOk">Қосу</button></div>`);
    $('nRole').addEventListener('change', () => { const c = $('nRole').value === 'client'; $('nCliL').classList.toggle('hidden', !c); $('nEmpL').classList.toggle('hidden', c); });
    $('mOk').addEventListener('click', async () => {
      try {
        const u = $('nUser').value.trim(), p = $('nPass').value;
        if (!u || p.length < 6) throw new RentalError('Логин міндетті, құпиясөз кемінде 6 таңба.');
        const salt = hex(crypto.getRandomValues(new Uint8Array(16)));
        const h = await pbkdf2(p, salt), isC = $('nRole').value === 'client';
        transaction(() => run('INSERT INTO users (username, password_hash, salt, role, client_id, employee_id) VALUES (:u, :h, :s, :r, :c, :e)',
          { ':u': u, ':h': h, ':s': salt, ':r': $('nRole').value, ':c': isC ? +$('nCli').value : null, ':e': isC ? null : +$('nEmp').value }));
        closeModal(); toast('Пайдаланушы қосылды.'); load();
      } catch (e) { $('mErr').textContent = e.message; }
    });
  });
  $('uDel').addEventListener('click', guard(() => {
    if (!sel) throw new RentalError('Пайдаланушыны таңдаңыз.');
    if (sel.user_id === user.user_id) throw new RentalError('Өз тіркелгіңізді жоюға болмайды.');
    transaction(() => run('DELETE FROM users WHERE user_id = :id', { ':id': sel.user_id })); toast('Жойылды.'); load();
  }));
  $('uBackup').addEventListener('click', guard(() => {
    const ic = val('PRAGMA integrity_check'), fk = all('PRAGMA foreign_key_check').length;
    if (ic !== 'ok' || fk) throw new RentalError(`Тұтастық бұзылған: ${ic}, FK қателері: ${fk}`);
    const d = new Date(), name = `rental_${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}_${pad(d.getHours())}${pad(d.getMinutes())}.db`;
    const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([db.export()], { type: 'application/x-sqlite3' }));
    a.download = name; a.click(); URL.revokeObjectURL(a.href);
    toast(`Тексеріс: ok, FK қатесі 0. ${name} жүктелді.`);
  }));
  $('uReset').addEventListener('click', () => {
    modal(`<h2>Бастапқы күйге қайтару</h2><p>Осы браузерде енгізілген барлық өзгерістер жойылып, деректер базасы бастапқы күйге қайтарылады.</p>
      <div class="buttons"><button onclick="closeModal()">Жоқ</button><button class="primary" id="mOk">Иә</button></div>`);
    $('mOk').addEventListener('click', async () => { await idbClear(); try { sessionStorage.removeItem('prokatUser'); } catch { /* */ } location.reload(); });
  });
  load();
}

boot().catch((e) => { $('loading').textContent = 'Қате: ' + e.message; });
