const HARDWARE_TYPES = [
  'Printer',
  'System Unit',
  'Scanner',
  'Desktop',
  'Laptop',
  'Monitor',
  'Others'
];

// =========================================================
// STATE MANAGEMENT & API
// =========================================================
function normalizeIssueStatus(rawStatus) {
  if (
    rawStatus === 'Pending' ||
    rawStatus === 'Working On' ||
    rawStatus === 'Issue in Progress' ||
    rawStatus === 'In Progress'
  ) {
    return 'Issue in Progress';
  }
  if (rawStatus === 'Dispatch') return 'Dispatch';
  return 'Recorded';
}

function getCookie(name) {
  const entry = document.cookie
    .split('; ')
    .find((cookie) => cookie.startsWith(`${name}=`));
  return entry ? decodeURIComponent(entry.slice(name.length + 1)) : '';
}

async function apiRequest(url, method = 'GET', values = {}) {
  const options = {
    method,
    credentials: 'same-origin',
    headers: {}
  };
  if (method !== 'GET') {
    const csrfToken = getCookie('csrftoken');
    if (!csrfToken) throw new Error('Refresh the page and try again.');
    options.headers['Content-Type'] = 'application/x-www-form-urlencoded;charset=UTF-8';
    options.headers['X-CSRFToken'] = csrfToken;
    options.body = new URLSearchParams(values);
  }

  const response = await fetch(url, options);
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || 'The request could not be completed.');
  }
  return payload;
}

function replaceIssues(issues, branches) {
  if (!Array.isArray(issues)) {
    throw new Error('The server returned an invalid issue list.');
  }
  if (!Array.isArray(branches)) {
    throw new Error('The server returned an invalid branch list.');
  }
  if (branches.some((branch) => !branch || typeof branch.name !== 'string')) {
    throw new Error('The server returned an invalid branch entry.');
  }
  db = {
    issues: issues.map((issue) => ({
      ...issue,
      issueStatus: normalizeIssueStatus(issue.issueStatus)
    })),
    branches
  };
  populateBranchDropdowns();
  populateOfficerFilterDropdown();
  renderMachineIssueView();
  renderInventoryView();
}

function updateIssueFromServer(issue) {
  const index = db.issues.findIndex((existing) => existing.id === issue.id);
  if (index === -1) db.issues.unshift(issue);
  else db.issues[index] = issue;
}

let db = { issues: [], branches: [] };
let officerSession = null;
let issueMyIssuesOnly = false;
let currentView = 'issue';
let toastTimer = null;
let modalClockTimer = null;
let inlineClockTimer = null;

// =========================================================
// UTILITY HELPERS
// =========================================================
function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function formatExactTimestamp(dateObj = new Date()) {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, '0');
  const d = String(dateObj.getDate()).padStart(2, '0');
  const hh = String(dateObj.getHours()).padStart(2, '0');
  const mm = String(dateObj.getMinutes()).padStart(2, '0');
  const ss = String(dateObj.getSeconds()).padStart(2, '0');
  return `${y}-${m}-${d} ${hh}:${mm}:${ss}`;
}

function formatTodayDate() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function getIssueStatusBadgeClass(status) {
  switch (status) {
    case 'Recorded':
      return 'status-warn';
    case 'Issue in Progress':
      return 'status-progress';
    case 'Dispatch':
      return 'status-good';
    default:
      return 'status-neutral';
  }
}

function getAllBranches() {
  return db.branches
    .map((branch) => branch.name)
    .filter(Boolean)
    .sort((a, b) => {
      const headOffice = 'Head Office';
      if (a === headOffice) return -1;
      if (b === headOffice) return 1;
      return a.localeCompare(b);
    });
}

function getBranchFilterValue(inputId) {
  const input = document.getElementById(inputId);
  return input?.value || 'ALL';
}

function setBranchDropdownLabel(inputId, branchName) {
  const dropdown = document.querySelector(
    `[data-branch-dropdown="${inputId}"]`
  );
  const label = dropdown?.querySelector('[data-branch-label]');
  if (label) label.textContent = branchName;
}

function setBranchFilterValue(inputId, branchName) {
  const input = document.getElementById(inputId);
  if (!input) return;
  const value = branchName || 'ALL';
  input.value = value;
  setBranchDropdownLabel(
    inputId,
    value === 'ALL' ? 'All Branches (Bank-Wide)' : value
  );
}

function renderBranchDropdownOptions(inputId, query = '') {
  const dropdown = document.querySelector(
    `[data-branch-dropdown="${inputId}"]`
  );
  const optionsEl = dropdown?.querySelector('.branch-dropdown-options');
  if (!optionsEl) return;

  const selected = getBranchFilterValue(inputId);
  const searchTerm = query.trim();
  const normalizedQuery = searchTerm.toLowerCase();
  const branches = getAllBranches().filter(
    (branch) => !normalizedQuery || branch.toLowerCase().includes(normalizedQuery)
  );
  const options = branches.map((branch) => [branch, branch]);
  if (inputId !== 'record-branch' && !searchTerm) {
    options.unshift(['ALL', 'All Branches (Bank-Wide)']);
  }

  optionsEl.innerHTML = options.length
    ? options.map(([value, label]) => `
        <button
          type="button"
          class="branch-dropdown-option"
          role="option"
          data-branch-option="${escapeHtml(inputId)}"
          data-branch-value="${escapeHtml(value)}"
          aria-selected="${value === selected}"
        >${escapeHtml(label)}</button>
      `).join('')
    : '<div class="branch-dropdown-empty">No matching branches.</div>';
}

function closeBranchDropdown(dropdown, focusToggle = false) {
  const panel = dropdown.querySelector('.branch-dropdown-panel');
  const toggle = dropdown.querySelector('.branch-dropdown-toggle');
  panel.hidden = true;
  toggle.setAttribute('aria-expanded', 'false');
  if (focusToggle) toggle.focus();
}

function chooseBranch(inputId, branchName) {
  const input = document.getElementById(inputId);
  if (!input) return;

  if (inputId === 'record-branch') {
    input.value = branchName;
    setBranchDropdownLabel(inputId, branchName);
    syncRecordDepartmentField();
  } else {
    setBranchFilterValue(inputId, branchName);
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }

  const dropdown = document.querySelector(
    `[data-branch-dropdown="${inputId}"]`
  );
  closeBranchDropdown(dropdown, true);
}

function populateBranchDropdowns() {
  const branches = getAllBranches();

  ['issue-branch-filter', 'inv-branch-filter'].forEach((selectId) => {
    const filterInput = document.getElementById(selectId);
    if (filterInput) {
      const prev = getBranchFilterValue(selectId);
      setBranchFilterValue(
        selectId,
        prev !== 'ALL' && branches.includes(prev) ? prev : 'ALL'
      );
      renderBranchDropdownOptions(selectId);
    }
  });

  const recordBranchSelect = document.getElementById('record-branch');
  if (recordBranchSelect) {
    const prevVal = recordBranchSelect.value;
    recordBranchSelect.value = branches.includes(prevVal)
      ? prevVal
      : '';
    const dropdown = document.querySelector(
      '[data-branch-dropdown="record-branch"]'
    );
    const label = dropdown?.querySelector('[data-branch-label]');
    if (label) {
      label.textContent = recordBranchSelect.value || 'Select a branch';
    }
    renderBranchDropdownOptions('record-branch');
    syncRecordDepartmentField();
  }
}

function syncRecordDepartmentField() {
  const branchSelect = document.getElementById('record-branch');
  const deptField = document.getElementById('record-department-field');
  const deptInput = document.getElementById('record-department');
  if (!branchSelect || !deptField || !deptInput) return;

  const isHeadOffice =
    branchSelect.value === 'Head Office';
  deptField.hidden = !isHeadOffice;
  deptInput.required = isHeadOffice;
  if (!isHeadOffice) {
    deptInput.value = '';
  }
}

function showToast(message) {
  const toast = document.getElementById('toast');
  const msgEl = document.getElementById('toast-message');
  if (!toast || !msgEl) return;

  msgEl.textContent = message;
  toast.hidden = false;

  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.hidden = true;
  }, 3600);
}

// =========================================================
// NAVIGATION & MOBILE DRAWER
// =========================================================
function switchView(viewName, { fromHistory = false } = {}) {
  const resolvedView =
    viewName === 'inventory'
      ? 'inventory'
      : viewName === 'add-issue'
      ? 'add-issue'
      : 'issue';
  currentView = resolvedView;
  if (!fromHistory && window.history.state?.view !== resolvedView) {
    window.history.pushState(
      { supportManager: true, view: resolvedView },
      '',
      `${window.location.pathname}${window.location.search}#${resolvedView}`
    );
  }

  document.querySelectorAll('.view-section').forEach((sec) => {
    sec.hidden = sec.id !== `view-${resolvedView}`;
  });

  document.querySelectorAll('[data-nav]').forEach((btn) => {
    btn.classList.toggle('is-active', btn.dataset.nav === resolvedView);
  });

  const drawer = document.getElementById('mobile-nav-drawer');
  const toggleBtn = document.getElementById('mobile-menu-toggle');
  if (drawer && toggleBtn) {
    drawer.hidden = true;
    toggleBtn.setAttribute('aria-expanded', 'false');
  }

  if (resolvedView === 'issue') {
    renderMachineIssueView();
  } else if (resolvedView === 'inventory') {
    renderInventoryView();
  } else {
    populateBranchDropdowns();
  }
}

function openMachinesDashboardFromIssue(options = 'ALL') {
  const opts =
    typeof options === 'string'
      ? { status: options }
      : options && typeof options === 'object'
      ? options
      : {};
  const targetStatus = opts.status || 'ALL';
  const targetType = opts.type || 'ALL';

  populateBranchDropdowns();
  populateOfficerFilterDropdown();
  const branchFilter =
    opts.branch || getBranchFilterValue('issue-branch-filter');
  const invBranch = document.getElementById('inv-branch-filter');
  const invOfficer = document.getElementById('inv-officer-filter');
  const invStatus = document.getElementById('inv-issue-status-filter');
  const invType = document.getElementById('inv-type-filter');
  const invSearch = document.getElementById('inv-search-input');
  const invDateFrom = document.getElementById('inv-date-from');
  const invDateTo = document.getElementById('inv-date-to');

  if (invBranch) setBranchFilterValue('inv-branch-filter', branchFilter);
  if (invOfficer) {
    if (opts.officer) {
      invOfficer.value = opts.officer;
    } else {
      invOfficer.value = issueMyIssuesOnly && officerSession?.name ? 'MY_ISSUES' : 'ALL';
    }
  }
  if (invStatus) invStatus.value = targetStatus;
  if (invType) invType.value = targetType;
  if (invSearch) invSearch.value = '';
  if (invDateFrom) invDateFrom.value = '';
  if (invDateTo) invDateTo.value = '';

  switchView('inventory');
}

// =========================================================
// VIEW 1: MACHINE ISSUE & STAGE SUMMARY CARDS (HOME)
// =========================================================
function startInlineClock() {
  if (inlineClockTimer) clearInterval(inlineClockTimer);
  const update = () => {
    const el = document.getElementById('inline-issue-live-timestamp');
    if (el) el.textContent = formatExactTimestamp(new Date());
  };
  update();
  inlineClockTimer = setInterval(update, 1000);
}

function issueMatchesOfficer(issue, officerFilter) {
  if (!officerFilter || officerFilter === 'ALL') return true;
  const targetName =
    officerFilter === 'MY_ISSUES' ? officerSession?.name || '' : officerFilter;
  if (!targetName) return false;
  const targetLower = targetName.toLowerCase();
  if (String(issue.handledBy || '').toLowerCase() === targetLower) return true;
  if (String(issue.progressBy || '').toLowerCase() === targetLower) return true;
  if (String(issue.dispatchedBy || '').toLowerCase() === targetLower) return true;
  if (
    Array.isArray(issue.workedBy) &&
    issue.workedBy.some((n) => String(n || '').toLowerCase() === targetLower)
  ) {
    return true;
  }
  return false;
}

function populateOfficerFilterDropdown() {
  const select = document.getElementById('inv-officer-filter');
  if (!select) return;

  const prevVal = select.value || 'ALL';
  const nameSet = new Set();
  db.issues.forEach((issue) => {
    if (issue.handledBy) nameSet.add(issue.handledBy);
    if (issue.progressBy) nameSet.add(issue.progressBy);
    if (issue.dispatchedBy) nameSet.add(issue.dispatchedBy);
    if (Array.isArray(issue.workedBy)) {
      issue.workedBy.forEach((n) => {
        if (n) nameSet.add(n);
      });
    }
  });
  if (officerSession?.name) {
    nameSet.add(officerSession.name);
  }

  const sortedNames = Array.from(nameSet).sort((a, b) => a.localeCompare(b));
  let optionsHtml = '<option value="ALL">All Officers</option>';
  if (officerSession?.name) {
    optionsHtml += `<option value="MY_ISSUES">My Issues (${escapeHtml(officerSession.name)})</option>`;
  }
  optionsHtml += sortedNames
    .map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`)
    .join('');

  select.innerHTML = optionsHtml;

  if (prevVal === 'MY_ISSUES' && officerSession?.name) {
    select.value = 'MY_ISSUES';
  } else if (prevVal !== 'ALL' && sortedNames.includes(prevVal)) {
    select.value = prevVal;
  } else {
    select.value = 'ALL';
  }
}

async function handleInlineIssueSubmit(e) {
  e.preventDefault();
  const machineTag = document.getElementById('record-machine-tag').value.trim().toUpperCase();
  const branch = document.getElementById('record-branch').value;
  const departmentInput = document.getElementById('record-department');
  const department = branch === 'Head Office' && departmentInput
    ? departmentInput.value.trim()
    : '';
  const serialNumber = document.getElementById('record-serial-number').value.trim().toUpperCase();
  const hardwareType = document.getElementById('record-hardware-type').value;
  const jiraReference = document.getElementById('record-jira-reference').value.trim();
  const description = document.getElementById('record-issue-description').value.trim();

  if (!machineTag || !serialNumber || !description) {
    showToast('Please enter the machine tag, serial number, and issue details');
    return;
  }

  if (!getAllBranches().includes(branch)) {
    showToast('Choose a valid branch from the list');
    document.getElementById('record-branch')?.focus();
    return;
  }

  if (branch === 'Head Office' && !department) {
    showToast('Please enter the Head Office department');
    if (departmentInput) departmentInput.focus();
    return;
  }

  try {
    const result = await apiRequest('/api/issues/create/', 'POST', {
      machine_tag: machineTag,
      branch,
      department,
      serial_number: serialNumber,
      hardware_type: hardwareType,
      summary: description,
      jira_reference: jiraReference
    });
    updateIssueFromServer(result.issue);
    document.getElementById('record-machine-tag').value = '';
    if (departmentInput) departmentInput.value = '';
    document.getElementById('record-serial-number').value = '';
    document.getElementById('record-issue-description').value = '';
    document.getElementById('record-jira-reference').value = '';
    populateBranchDropdowns();
    populateOfficerFilterDropdown();
    renderMachineIssueView();
    if (currentView === 'inventory') renderInventoryView();
    showToast(`Recorded issue for ${machineTag} (${hardwareType})`);
  } catch (error) {
    showToast(error.message);
  }
}

async function handleAddToProgress(issueId) {
  const issue = db.issues.find((item) => item.id === issueId);
  if (!issue) return;
  if (normalizeIssueStatus(issue.issueStatus) !== 'Recorded') return;

  try {
    const result = await apiRequest(
      `/api/issues/${encodeURIComponent(issueId)}/status/`,
      'POST',
      { status: 'Issue in Progress' }
    );
    updateIssueFromServer(result.issue);
    renderMachineIssueView();
    if (currentView === 'inventory') renderInventoryView();
    showToast(`Added ${issue.machineTag} to Issue in Progress`);
  } catch (error) {
    showToast(error.message);
  }
}

function renderMachineIssueView() {
  populateBranchDropdowns();

  const branchFilter = getBranchFilterValue('issue-branch-filter');
  const filterByMe = Boolean(issueMyIssuesOnly && officerSession?.name);

  const issueMyBtn = document.getElementById('btn-issue-my-issues');
  if (issueMyBtn) {
    issueMyBtn.hidden = !officerSession?.name;
    issueMyBtn.classList.toggle('is-active', filterByMe);
    issueMyBtn.setAttribute('aria-pressed', String(filterByMe));
    issueMyBtn.textContent = filterByMe ? 'Showing: My Issues' : 'My Issues';
  }

  const branchIssues = db.issues.filter((issue) => {
    if (branchFilter !== 'ALL' && issue.branch !== branchFilter) return false;
    if (filterByMe && !issueMatchesOfficer(issue, 'MY_ISSUES')) return false;
    return true;
  });

  const totalCount = branchIssues.length;
  const recordedCount = branchIssues.filter(
    (l) => normalizeIssueStatus(l.issueStatus) === 'Recorded'
  ).length;
  const inProgressCount = branchIssues.filter(
    (l) => normalizeIssueStatus(l.issueStatus) === 'Issue in Progress'
  ).length;
  const dispatchCount = branchIssues.filter(
    (l) => normalizeIssueStatus(l.issueStatus) === 'Dispatch'
  ).length;

  const subtitleEl = document.getElementById('issue-stage-subtitle');
  if (subtitleEl) {
    const scopeLabel = branchFilter === 'ALL' ? 'across all branches' : `for ${branchFilter}`;
    subtitleEl.textContent = filterByMe
      ? `Issues recorded or worked on by ${officerSession.name} (${scopeLabel})`
      : `Number of issues in each stage ${scopeLabel}`;
  }

  const cardsEl = document.getElementById('issue-stage-cards');
  if (!cardsEl) return;

  cardsEl.innerHTML = `
    <button type="button" class="stage-count-card" data-stage-jump="ALL">
      <div class="stage-count-head">
        <span class="stage-count-label">Total Machine Issues</span>
        <span class="status-badge status-neutral">All Stages</span>
      </div>
      <div class="stage-count-value">${totalCount}</div>
      <div class="stage-count-sub">${branchFilter === 'ALL' ? 'All branches & Head Office' : escapeHtml(branchFilter)}</div>
    </button>
    <button type="button" class="stage-count-card" data-stage-jump="Recorded">
      <div class="stage-count-head">
        <span class="stage-count-label">Recorded</span>
        <span class="status-badge status-warn">Recorded</span>
      </div>
      <div class="stage-count-value">${recordedCount}</div>
      <div class="stage-count-sub">Awaiting IT support officer action</div>
    </button>
    <button type="button" class="stage-count-card" data-stage-jump="Issue in Progress">
      <div class="stage-count-head">
        <span class="stage-count-label">Issue in Progress</span>
        <span class="status-badge status-progress">In Progress</span>
      </div>
      <div class="stage-count-value">${inProgressCount}</div>
      <div class="stage-count-sub">Being worked on before dispatch</div>
    </button>
    <button type="button" class="stage-count-card" data-stage-jump="Dispatch">
      <div class="stage-count-head">
        <span class="stage-count-label">Dispatch</span>
        <span class="status-badge status-good">Dispatched</span>
      </div>
      <div class="stage-count-value">${dispatchCount}</div>
      <div class="stage-count-sub">Completed &amp; dispatched</div>
    </button>
  `;

  renderDashboardStatistics(branchIssues);
}

function renderDashboardStatistics(scopedIssues) {
  const hwEl = document.getElementById('dashboard-hardware-stats');
  const branchEl = document.getElementById('dashboard-branch-stats');
  const regionEl = document.getElementById('dashboard-region-stats');
  if (!hwEl || !branchEl || !regionEl) return;

  const totalCount = scopedIssues.length;
  const hwMap = {};
  HARDWARE_TYPES.forEach((type) => {
    hwMap[type] = { total: 0, open: 0, dispatched: 0 };
  });
  const branchMap = {};
  const regionMap = {};

  scopedIssues.forEach((issue) => {
    const hw = issue.hardwareType || 'Others';
    const isDispatched = normalizeIssueStatus(issue.issueStatus) === 'Dispatch';

    if (!hwMap[hw]) hwMap[hw] = { total: 0, open: 0, dispatched: 0 };
    hwMap[hw].total += 1;
    if (isDispatched) {
      hwMap[hw].dispatched += 1;
    } else {
      hwMap[hw].open += 1;
    }

    const br = issue.branch || 'Head Office';
    if (!branchMap[br]) branchMap[br] = { total: 0, open: 0, dispatched: 0 };
    branchMap[br].total += 1;
    if (isDispatched) {
      branchMap[br].dispatched += 1;
    } else {
      branchMap[br].open += 1;
    }

    const branchRecord = db.branches.find(
      (branch) => branch.name === br
    );
    const region = issue.region
      || (branchRecord ? branchRecord.region : '')
      || 'Unassigned Region';
    regionMap[region] = (regionMap[region] || 0) + 1;
  });

  const sortedHardware = Object.entries(hwMap)
    .sort((a, b) => b[1].total - a[1].total || b[1].open - a[1].open)
    .slice(0, 5);
  if (totalCount === 0) {
    hwEl.innerHTML = '<p class="stat-empty">No hardware issues in the selected view.</p>';
  } else {
    hwEl.innerHTML = sortedHardware
      .map(([type, stats]) => {
        const pct = totalCount > 0 ? Math.round((stats.total / totalCount) * 100) : 0;
        return `
          <button type="button" class="stat-row-btn" data-dash-type="${escapeHtml(type)}">
            <div class="stat-row-top">
              <span class="stat-row-name">${escapeHtml(type)}</span>
              <span class="stat-row-meta">${stats.total} ${stats.total === 1 ? 'issue' : 'issues'} · ${pct}%</span>
            </div>
            <div class="stat-bar-track" aria-hidden="true">
              <div class="stat-bar-fill" style="width: ${pct}%"></div>
            </div>
          </button>
        `;
      })
      .join('');
  }

  const sortedBranches = Object.entries(branchMap)
    .sort((a, b) => b[1].total - a[1].total || b[1].open - a[1].open)
    .slice(0, 5);
  if (sortedBranches.length === 0) {
    branchEl.innerHTML = '<p class="stat-empty">No branch issues in the selected view.</p>';
  } else {
    branchEl.innerHTML = sortedBranches
      .map(([branch, stats]) => {
        const pct = totalCount > 0 ? Math.round((stats.total / totalCount) * 100) : 0;
        return `
          <button type="button" class="stat-row-btn" data-dash-branch="${escapeHtml(branch)}">
            <div class="stat-row-top">
              <span class="stat-row-name">${escapeHtml(branch)}</span>
              <span class="stat-row-meta">${stats.open} open · ${stats.dispatched} disp</span>
            </div>
            <div class="stat-bar-track" aria-hidden="true">
              <div class="stat-bar-fill" style="width: ${pct}%"></div>
            </div>
          </button>
        `;
      })
      .join('');
  }

  const regionColors = [
    '#005a32',
    '#00a859',
    '#73bf26',
    '#0369a1',
    '#d97706',
  ];
  const sortedRegions = Object.entries(regionMap)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 5);

  if (sortedRegions.length === 0 || totalCount === 0) {
    regionEl.innerHTML = '<p class="stat-empty">No region issues in the selected view.</p>';
  } else {
    let currentPercent = 0;
    const pieSegments = sortedRegions.map(([region, count], index) => {
      const start = currentPercent;
      const percent = (count / totalCount) * 100;
      currentPercent += percent;
      return `${regionColors[index]} ${start}% ${currentPercent}%`;
    });

    regionEl.innerHTML = `
      <div
        class="region-pie-chart"
        role="img"
        aria-label="Top 5 regions pie chart"
        style="background: conic-gradient(${pieSegments.join(', ')})"
      ></div>
      <div class="region-chart-legend">
        ${sortedRegions.map(([region, count], index) => {
          const pct = Math.round((count / totalCount) * 100);
          return `
            <div class="region-legend-row">
              <span class="region-legend-dot" style="background: ${regionColors[index]}"></span>
              <span class="region-legend-name" title="${escapeHtml(region)}">${escapeHtml(region)}</span>
              <span>${count} · ${pct}%</span>
            </div>
          `;
        }).join('')}
      </div>
    `;
  }
}

// =========================================================
// VIEW 2: MACHINES ISSUES DASHBOARD (1-TO-1 WITH MACHINE ISSUE)
// =========================================================
function extractIsoDate(timestampStr) {
  const raw = String(timestampStr || '').trim();
  const match = raw.match(/^(\d{4}-\d{2}-\d{2})/);
  return match ? match[1] : '';
}

function formatHumanDateWithDay(isoDateStr) {
  if (!isoDateStr) return '';
  const parts = isoDateStr.split('-').map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return isoDateStr;
  const [y, m, d] = parts;
  const dt = new Date(y, m - 1, d);
  return dt.toLocaleDateString('en-GB', {
    weekday: 'short',
    day: '2-digit',
    month: 'short',
    year: 'numeric'
  });
}

function getFilteredDashboardIssues() {
  const branchFilter = getBranchFilterValue('inv-branch-filter');
  const officerFilter = document.getElementById('inv-officer-filter')?.value || 'ALL';
  const startDate = document.getElementById('inv-date-from')?.value || '';
  const endDate = document.getElementById('inv-date-to')?.value || '';
  const searchQ = (document.getElementById('inv-search-input')?.value || '').trim().toLowerCase();
  const typeFilter = document.getElementById('inv-type-filter')?.value || 'ALL';
  const issueStatusFilter = document.getElementById('inv-issue-status-filter')?.value || 'ALL';

  const scopedIssues = db.issues.filter((issue) => {
    if (branchFilter !== 'ALL' && issue.branch !== branchFilter) return false;
    if (!issueMatchesOfficer(issue, officerFilter)) return false;

    if (startDate || endDate) {
      const logDate = extractIsoDate(issue.timestamp);
      if (!logDate) return false;
      if (startDate && logDate < startDate) return false;
      if (endDate && logDate > endDate) return false;
    }

    return true;
  });

  const tableIssues = scopedIssues.filter((issue) => {
    const status = normalizeIssueStatus(issue.issueStatus);
    if (typeFilter !== 'ALL' && issue.hardwareType !== typeFilter) return false;
    if (issueStatusFilter !== 'ALL' && status !== issueStatusFilter) return false;

    if (searchQ) {
      const workedList = Array.isArray(issue.workedBy) ? issue.workedBy.join(' ') : '';
      const haystack = `${issue.id} ${issue.machineTag} ${issue.serialNumber || ''} ${issue.hardwareType} ${issue.branch} ${issue.department || ''} ${issue.handledBy || ''} ${issue.progressBy || ''} ${issue.dispatchedBy || ''} ${workedList} ${status} ${issue.summary} ${issue.dispatchNote || ''} ${issue.jiraReference || ''} ${issue.waybillNumber || ''}`.toLowerCase();
      if (!haystack.includes(searchQ)) return false;
    }
    return true;
  });

  return {
    branchFilter,
    officerFilter,
    startDate,
    endDate,
    scopedIssues,
    tableIssues
  };
}

function renderInventoryView() {
  populateBranchDropdowns();
  populateOfficerFilterDropdown();

  const {
    branchFilter,
    officerFilter,
    startDate,
    endDate,
    scopedIssues,
    tableIssues
  } = getFilteredDashboardIssues();

  const invMyBtn = document.getElementById('btn-inv-my-issues');
  if (invMyBtn) {
    const isMyActive = Boolean(officerSession?.name && officerFilter === 'MY_ISSUES');
    invMyBtn.hidden = !officerSession?.name;
    invMyBtn.classList.toggle('is-active', isMyActive);
    invMyBtn.setAttribute('aria-pressed', String(isMyActive));
    invMyBtn.textContent = isMyActive ? 'Showing: My Issues' : 'My Issues';
  }

  const totalMachineIssues = scopedIssues.length;

  let dateRangeLabel = '';
  if (startDate && endDate) {
    dateRangeLabel = `${formatHumanDateWithDay(startDate)} – ${formatHumanDateWithDay(endDate)}`;
  } else if (startDate) {
    dateRangeLabel = `From ${formatHumanDateWithDay(startDate)} onwards`;
  } else if (endDate) {
    dateRangeLabel = `Up to ${formatHumanDateWithDay(endDate)}`;
  }

  const resolvedOfficerLabel =
    officerFilter === 'MY_ISSUES'
      ? officerSession?.name || 'My Issues'
      : officerFilter !== 'ALL'
      ? officerFilter
      : '';

  const titleEl = document.getElementById('machines-table-title');
  if (titleEl) {
    const baseTitle =
      branchFilter === 'ALL'
        ? `Recorded Machine Issues (${tableIssues.length})`
        : `${branchFilter} — Machine Issues (${tableIssues.length})`;
    titleEl.textContent = resolvedOfficerLabel
      ? `${resolvedOfficerLabel} — ${baseTitle}`
      : baseTitle;
  }

  const subtitleEl = document.getElementById('machines-table-subtitle');
  if (subtitleEl) {
    if (resolvedOfficerLabel && dateRangeLabel) {
      subtitleEl.textContent = `Showing issues recorded or worked on by ${resolvedOfficerLabel} between ${dateRangeLabel}`;
    } else if (resolvedOfficerLabel) {
      subtitleEl.textContent = `Showing issues recorded or worked on by ${resolvedOfficerLabel}`;
    } else if (dateRangeLabel) {
      subtitleEl.textContent = `Showing issues recorded between ${dateRangeLabel}`;
    } else {
      subtitleEl.textContent =
        'Use the filters below to search, filter, and manage recorded machine issues';
    }
  }

  const tbody = document.getElementById('inventory-tbody');
  if (tableIssues.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="9" class="empty-cell">${
          totalMachineIssues === 0
            ? 'Total Machine Issues is 0. Record an issue from the Add Machine Issue tab to populate this view.'
            : 'No machine issues match the selected branch, date range, or filter criteria.'
        }</td>
      </tr>
    `;
    return;
  }

  const formatCompactStamp = (ts) => {
    const raw = String(ts || '').trim();
    const match = raw.match(/^(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})/);
    if (!match) return { date: raw, time: '' };
    return { date: match[1], time: match[2] };
  };

  tbody.innerHTML = tableIssues
    .map((issue) => {
      const status = normalizeIssueStatus(issue.issueStatus);

      let rowActionHtml = '';
      if (status === 'Recorded') {
        rowActionHtml = `
          <button type="button" class="btn btn-secondary btn-table-action" data-action="add-to-progress" data-issue-id="${escapeHtml(issue.id)}">
            Progress Issue
          </button>
        `;
      } else if (status === 'Issue in Progress') {
        rowActionHtml = `
          <button type="button" class="btn btn-primary btn-table-action" data-action="open-dispatch" data-issue-id="${escapeHtml(issue.id)}">
            Dispatch
          </button>
        `;
      }

      let dispatchDetailsHtml = '';
      if (status === 'Dispatch' && issue.dispatchNote) {
        dispatchDetailsHtml = `
          <div class="dispatch-note-box">
            <p class="dispatch-note-line"><strong>Work done note:</strong> ${escapeHtml(issue.dispatchNote)}</p>
          </div>
        `;
      }

      const recParts = formatCompactStamp(issue.timestamp);
      const stageTimestamp = status === 'Dispatch'
        ? issue.dispatchAt
        : status === 'Issue in Progress'
          ? issue.progressAt
          : null;
      const updParts = stageTimestamp ? formatCompactStamp(stageTimestamp) : null;
      const updatedSubHtml = updParts
        ? `<span class="issue-time-sub" title="${escapeHtml(stageTimestamp)}">${status === 'Dispatch' ? 'Disp' : 'Prog'} ${escapeHtml(updParts.date.slice(5))} ${escapeHtml(updParts.time)}</span>`
        : '';
      const jiraHtml = issue.jiraReference
        ? `<p class="issue-detail-text"><strong>Jira:</strong> ${escapeHtml(issue.jiraReference)}</p>`
        : '';
      const waybillHtml = issue.waybillNumber
        ? `<p class="issue-detail-text"><strong>Waybill:</strong> ${escapeHtml(issue.waybillNumber)}</p>`
        : '';
      const dispatchOfficerHtml = issue.dispatchedBy
        ? `<span class="issue-branch-sub">Dispatch: ${escapeHtml(issue.dispatchedBy)}</span>`
        : '';
      const progressOfficerHtml = issue.progressBy
        ? `<span class="issue-branch-sub">Progress: ${escapeHtml(issue.progressBy)}</span>`
        : '';
      const officerCellHtml = issue.handledBy
        ? `<div class="issue-branch-stack"><span class="officer-cell-name">Recorded: ${escapeHtml(issue.handledBy)}</span>${progressOfficerHtml}${dispatchOfficerHtml}</div>`
        : '<span class="mono-muted">—</span>';

      const branchCellHtml =
        issue.branch === 'Head Office' && issue.department
          ? `<div class="issue-branch-stack"><span>${escapeHtml(issue.branch)}</span><span class="issue-branch-sub">${escapeHtml(issue.department)}</span></div>`
          : escapeHtml(issue.branch);

      return `
        <tr>
          <td data-label="Machine Tag"><span class="mono-id">${escapeHtml(issue.machineTag)}</span></td>
          <td data-label="Serial No."><span class="mono-muted">${escapeHtml(issue.serialNumber || '—')}</span></td>
          <td data-label="Hardware"><span class="status-badge status-neutral">${escapeHtml(issue.hardwareType)}</span></td>
          <td data-label="Branch" class="col-branch">${branchCellHtml}</td>
          <td data-label="Issue & Work Note" class="issue-detail-cell">
            <p class="issue-detail-text">${escapeHtml(issue.summary)}</p>
            ${jiraHtml}
            ${waybillHtml}
            ${dispatchDetailsHtml}
          </td>
          <td data-label="Status">
            <span class="status-badge ${getIssueStatusBadgeClass(status)}">${escapeHtml(status)}</span>
          </td>
          <td data-label="Officer" class="col-officer">${officerCellHtml}</td>
          <td data-label="Recorded" class="col-time">
            <div class="issue-time-stack" title="${escapeHtml(issue.timestamp)}">
              <span class="mono-muted">${escapeHtml(recParts.date)}${recParts.time ? ` ${escapeHtml(recParts.time)}` : ''}</span>
              ${updatedSubHtml}
            </div>
          </td>
          <td class="col-actions">
            <div class="row-actions">
              ${rowActionHtml}
            </div>
          </td>
        </tr>
      `;
    })
    .join('');
}

function exportMachinesCsv() {
  const { branchFilter, startDate, endDate, tableIssues } = getFilteredDashboardIssues();
  const headers = [
    'Issue ID',
    'Recorded Date',
    'Progress Date',
    'Dispatch Date',
    'Status',
    'Status Updated At',
    'Branch',
    'Department',
    'Machine Tag',
    'Serial Number',
    'Hardware Type',
    'Jira Reference',
    'Waybill Number',
    'Issue Details',
    'Work done note',
    'Recorded Officer',
    'Progress Officer',
    'Dispatch Officer'
  ];

  const escapeCsv = (val) => `"${String(val ?? '').replace(/"/g, '""')}"`;

  const rows = tableIssues.map((l) =>
    [
      l.id,
      l.timestamp,
      l.progressAt || '',
      l.dispatchAt || '',
      normalizeIssueStatus(l.issueStatus),
      l.statusUpdatedAt || '',
      l.branch,
      l.branch === 'Head Office' ? l.department || '' : '',
      l.machineTag,
      l.serialNumber || '',
      l.hardwareType,
      l.jiraReference || '',
      l.waybillNumber || '',
      l.summary,
      l.dispatchNote || '',
      l.handledBy || '',
      l.progressBy || '',
      l.dispatchedBy || ''
    ]
      .map(escapeCsv)
      .join(',')
  );

  const csvContent = [headers.map(escapeCsv).join(','), ...rows].join('\n');
  const blob = new Blob(['\uFEFF', csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  const slug =
    branchFilter === 'ALL'
      ? 'all-branches'
      : branchFilter.toLowerCase().replace(/[^a-z0-9]+/g, '-');
  const dateSlug =
    startDate && endDate
      ? `-${startDate}-to-${endDate}`
      : startDate
      ? `-from-${startDate}`
      : endDate
      ? `-to-${endDate}`
      : `-${formatTodayDate()}`;
  link.href = url;
  link.download = `adb-machines-issues-dashboard-${slug}${dateSlug}.csv`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
  showToast(`Exported ${tableIssues.length} issue record${tableIssues.length === 1 ? '' : 's'} to CSV`);
}

// =========================================================
// DISPATCH MODAL HANDLERS
// =========================================================
function startLiveTimestamp(elementId) {
  stopLiveTimestamp();
  const update = () => {
    const el = document.getElementById(elementId);
    if (el) el.textContent = formatExactTimestamp(new Date());
  };
  update();
  modalClockTimer = setInterval(update, 1000);
}

function stopLiveTimestamp() {
  if (modalClockTimer) {
    clearInterval(modalClockTimer);
    modalClockTimer = null;
  }
}

function openDispatchModal(issueId) {
  const issue = db.issues.find((item) => item.id === issueId);
  if (!issue) return;
  if (normalizeIssueStatus(issue.issueStatus) !== 'Issue in Progress') return;

  const branchLabel =
    issue.branch === 'Head Office' && issue.department
      ? `${issue.branch} (${issue.department})`
      : issue.branch;

  document.getElementById('dispatch-issue-id').value = issue.id;
  document.getElementById('dispatch-modal-subtitle').textContent = `${issue.machineTag} · ${issue.hardwareType} · ${branchLabel}`;
  document.getElementById('dispatch-work-note').value = '';
  document.getElementById('dispatch-waybill-number').value = '';
  const dispatchOfficerName = document.getElementById('dispatch-officer-name');
  if (dispatchOfficerName) {
    dispatchOfficerName.textContent = officerSession?.name || 'Not signed in';
  }

  const previewEl = document.getElementById('dispatch-issue-preview');
  if (previewEl) {
    const officerMetaHtml = issue.handledBy
      ? `<p class="dispatch-preview-summary"><strong>Recorded Officer:</strong> ${escapeHtml(issue.handledBy)}</p>`
      : '';
    const progressOfficerMetaHtml = issue.progressBy
      ? `<p class="dispatch-preview-summary"><strong>Progress Officer:</strong> ${escapeHtml(issue.progressBy)}</p>`
      : '';
    previewEl.innerHTML = `
      <div class="dispatch-preview-meta">
        <span class="mono-id">${escapeHtml(issue.machineTag)}</span>
        ${issue.serialNumber ? `<span class="meta-sep" aria-hidden="true">&middot;</span><span class="mono-muted">S/N ${escapeHtml(issue.serialNumber)}</span>` : ''}
        <span class="meta-sep" aria-hidden="true">&middot;</span>
        <span>${escapeHtml(issue.hardwareType)}</span>
        <span class="meta-sep" aria-hidden="true">&middot;</span>
        <span>${escapeHtml(branchLabel)}</span>
      </div>
      <p class="dispatch-preview-summary"><strong>Reported Issue:</strong> ${escapeHtml(issue.summary)}</p>
      ${officerMetaHtml}
      ${progressOfficerMetaHtml}
    `;
  }

  const modal = document.getElementById('modal-dispatch');
  if (!modal) return;
  modal.hidden = false;
  startLiveTimestamp('dispatch-live-timestamp');
  const noteInput = document.getElementById('dispatch-work-note');
  if (noteInput) setTimeout(() => noteInput.focus(), 40);
}

function closeAllModals() {
  stopLiveTimestamp();
  document.querySelectorAll('.modal-backdrop').forEach((m) => {
    m.hidden = true;
  });
}

async function handleDispatchSubmit(e) {
  e.preventDefault();
  const issueId = document.getElementById('dispatch-issue-id').value;
  const workNote = document.getElementById('dispatch-work-note').value.trim();
  const waybillNumber = document.getElementById('dispatch-waybill-number').value.trim();

  if (!workNote) {
    showToast('Please enter the work done note');
    return;
  }
  if (!waybillNumber) {
    showToast('Please enter the waybill number');
    document.getElementById('dispatch-waybill-number').focus();
    return;
  }

  const issue = db.issues.find((item) => item.id === issueId);
  if (!issue) return;

  try {
    const result = await apiRequest(
      `/api/issues/${encodeURIComponent(issueId)}/status/`,
      'POST',
      {
        status: 'Dispatch',
        dispatch_note: workNote,
        waybill_number: waybillNumber
      }
    );
    updateIssueFromServer(result.issue);
    closeAllModals();
    renderMachineIssueView();
    if (currentView === 'inventory') renderInventoryView();
    showToast(`Dispatched ${issue.machineTag} (${issue.hardwareType})`);
  } catch (error) {
    showToast(error.message);
  }
}

// =========================================================
// HOME PAGE LOGIN & IT SUPPORT OFFICER SESSION
// =========================================================
function getInitials(name) {
  const parts = String(name || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return 'IT';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function showHomeLoginError(message) {
  const banner = document.getElementById('home-login-error');
  if (!banner) return;
  if (!message) {
    banner.textContent = '';
    banner.hidden = true;
    return;
  }
  banner.textContent = message;
  banner.hidden = false;
}

function renderOfficerSessionUI() {
  const homeView = document.getElementById('home-login-view');
  const siteHeader = document.getElementById('site-header');
  const appWorkspace = document.getElementById('app-workspace');
  const headerName = document.getElementById('header-officer-name');
  const mobileAccountBtn = document.getElementById('mobile-btn-officer-account');
  const formOfficerName = document.getElementById('form-active-officer-name');
  const formOfficerBtn = document.getElementById('btn-form-officer-login');
  const avatarEl = document.getElementById('auth-avatar-initials');
  const profileNameEl = document.getElementById('auth-profile-name');
  const profileEmailEl = document.getElementById('auth-profile-email');

  const activeName = officerSession?.name || '';
  const activeEmail = officerSession?.email || '';
  const isSignedIn = Boolean(activeName);

  if (homeView) homeView.hidden = isSignedIn;
  if (siteHeader) siteHeader.hidden = !isSignedIn;
  if (appWorkspace) appWorkspace.hidden = !isSignedIn;

  if (!isSignedIn) {
    return;
  }

  if (headerName) headerName.textContent = activeName;
  if (mobileAccountBtn) {
    mobileAccountBtn.textContent = `${activeName} (Account)`;
  }

  if (formOfficerName) formOfficerName.textContent = activeName;
  if (formOfficerBtn) formOfficerBtn.textContent = 'Account';

  if (avatarEl) avatarEl.textContent = getInitials(activeName);
  if (profileNameEl) profileNameEl.textContent = activeName;
  if (profileEmailEl) profileEmailEl.textContent = activeEmail || 'Signed in as IT Support Officer';

  populateOfficerFilterDropdown();
  if (currentView === 'issue') {
    renderMachineIssueView();
  } else if (currentView === 'inventory') {
    renderInventoryView();
  }
}

function getViewFromLocation() {
  const view = window.location.hash.slice(1);
  return ['add-issue', 'issue', 'inventory'].includes(view) ? view : 'issue';
}

function openOfficerAccountModal() {
  const drawer = document.getElementById('mobile-nav-drawer');
  const toggleBtn = document.getElementById('mobile-menu-toggle');
  if (drawer && toggleBtn) {
    drawer.hidden = true;
    toggleBtn.setAttribute('aria-expanded', 'false');
  }

  renderOfficerSessionUI();
  const modal = document.getElementById('modal-officer-account');
  if (modal) modal.hidden = false;
}

async function handleHomeLoginSubmit(e) {
  e.preventDefault();
  showHomeLoginError('');

  const identifier = (document.getElementById('home-login-identifier')?.value || '').trim();
  const password = document.getElementById('home-login-password')?.value || '';

  if (!identifier || !password) {
    showHomeLoginError('Please enter your work email or full name and your password.');
    return;
  }

  try {
    const result = await apiRequest('/api/login/', 'POST', {
      identifier,
      password
    });
    officerSession = result.officer;
    replaceIssues(result.issues, result.branches);
    document.getElementById('form-home-login')?.reset();
    renderOfficerSessionUI();
    switchView('issue');
    showToast(`Signed in as ${officerSession.name}`);
  } catch (error) {
    showHomeLoginError(error.message);
  }
}

async function restoreOfficerSession() {
  const response = await fetch('/api/session/', { credentials: 'same-origin' });
  const result = await response.json();
  if (response.status === 401) {
    db = { issues: [], branches: [] };
    renderOfficerSessionUI();
    return;
  }
  if (!response.ok) {
    throw new Error(result.error || 'Unable to restore the officer session.');
  }
  officerSession = result.officer;
  replaceIssues(result.issues, result.branches);
  renderOfficerSessionUI();
  switchView(currentView);
}

async function handleOfficerSignOut() {
  try {
    await apiRequest('/api/logout/', 'POST');
  } catch (error) {
    showToast(error.message);
    return;
  }

  officerSession = null;
  db = { issues: [], branches: [] };
  issueMyIssuesOnly = false;
  const invOfficer = document.getElementById('inv-officer-filter');
  if (invOfficer) invOfficer.value = 'ALL';
  closeAllModals();
  showHomeLoginError('');
  renderOfficerSessionUI();
  showToast('Signed out of IT Support Officer session');
}

// =========================================================
// EVENT WIRING
// =========================================================
function init() {
  startInlineClock();
  currentView = getViewFromLocation();
  window.history.pushState(
    { supportManager: true, view: currentView },
    '',
    `${window.location.pathname}${window.location.search}#${currentView}`
  );
  window.addEventListener('popstate', (event) => {
    if (event.state?.supportManager && event.state.view) {
      switchView(event.state.view, { fromHistory: true });
    }
  });

  document.getElementById('brand-home-link').addEventListener('click', (e) => {
    e.preventDefault();
    switchView('issue');
  });

  document.querySelectorAll('[data-nav]').forEach((btn) => {
    btn.addEventListener('click', () => {
      switchView(btn.dataset.nav);
    });
  });

  const mobileToggle = document.getElementById('mobile-menu-toggle');
  const mobileDrawer = document.getElementById('mobile-nav-drawer');
  mobileToggle.addEventListener('click', () => {
    const isHidden = mobileDrawer.hidden;
    mobileDrawer.hidden = !isHidden;
    mobileToggle.setAttribute('aria-expanded', String(isHidden));
  });

  // Dashboard stage cards & statistics linked directly to Machine Issues
  document.getElementById('issue-branch-filter').addEventListener('change', () => {
    const branchVal = getBranchFilterValue('issue-branch-filter');
    const invBranch = document.getElementById('inv-branch-filter');
    if (invBranch) setBranchFilterValue('inv-branch-filter', branchVal);
    renderMachineIssueView();
  });
  document.querySelectorAll('[data-branch-dropdown]').forEach((dropdown) => {
    const inputId = dropdown.dataset.branchDropdown;
    const toggle = dropdown.querySelector('.branch-dropdown-toggle');
    const panel = dropdown.querySelector('.branch-dropdown-panel');
    const search = dropdown.querySelector('.branch-dropdown-search');
    const options = dropdown.querySelector('.branch-dropdown-options');

    toggle.addEventListener('click', () => {
      const shouldOpen = panel.hidden;
      document.querySelectorAll('.branch-dropdown-panel').forEach((otherPanel) => {
        closeBranchDropdown(otherPanel.closest('[data-branch-dropdown]'));
      });
      if (!shouldOpen) return;
      panel.hidden = false;
      toggle.setAttribute('aria-expanded', String(shouldOpen));
      search.value = '';
      renderBranchDropdownOptions(inputId);
      search.focus();
    });

    search.addEventListener('input', () => {
      renderBranchDropdownOptions(inputId, search.value);
    });

    search.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        options.querySelector('.branch-dropdown-option')?.focus();
      } else if (event.key === 'Escape') {
        event.preventDefault();
        closeBranchDropdown(dropdown, true);
      }
    });

    options.addEventListener('click', (event) => {
      const option = event.target.closest('[data-branch-option]');
      if (option) {
        chooseBranch(option.dataset.branchOption, option.dataset.branchValue);
      }
    });

    options.addEventListener('keydown', (event) => {
      const option = event.target.closest('.branch-dropdown-option');
      if (!option) return;
      const optionButtons = Array.from(
        options.querySelectorAll('.branch-dropdown-option')
      );
      const optionIndex = optionButtons.indexOf(option);
      if (event.key === 'ArrowDown' && optionButtons.length) {
        event.preventDefault();
        optionButtons[(optionIndex + 1) % optionButtons.length].focus();
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        if (optionIndex > 0) optionButtons[optionIndex - 1].focus();
        else search.focus();
      } else if (event.key === 'Escape') {
        event.preventDefault();
        closeBranchDropdown(dropdown, true);
      }
    });

    dropdown.addEventListener('focusout', (event) => {
      if (!dropdown.contains(event.relatedTarget)) {
        closeBranchDropdown(dropdown);
      }
    });
  });
  document.addEventListener('click', (event) => {
    if (event.target.closest('[data-branch-dropdown]')) return;
    document.querySelectorAll('[data-branch-dropdown]').forEach((dropdown) => {
      closeBranchDropdown(dropdown);
    });
  });
  document.getElementById('btn-issue-my-issues').addEventListener('click', () => {
    if (!officerSession?.name) return;
    issueMyIssuesOnly = !issueMyIssuesOnly;
    renderMachineIssueView();
  });
  document
    .getElementById('btn-view-issues-dashboard')
    .addEventListener('click', () => openMachinesDashboardFromIssue('ALL'));
  document
    .getElementById('btn-add-issue-from-dashboard')
    .addEventListener('click', () => switchView('add-issue'));
  document
    .getElementById('btn-add-issue-from-machines')
    .addEventListener('click', () => switchView('add-issue'));
  document
    .getElementById('btn-open-dashboard-from-stages')
    .addEventListener('click', () => openMachinesDashboardFromIssue('ALL'));

  document.getElementById('issue-stage-cards').addEventListener('click', (e) => {
    const card = e.target.closest('[data-stage-jump]');
    if (!card) return;
    openMachinesDashboardFromIssue({ status: card.dataset.stageJump || 'ALL' });
  });

  document.getElementById('dashboard-hardware-stats').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-dash-type]');
    if (!btn) return;
    openMachinesDashboardFromIssue({ type: btn.dataset.dashType || 'ALL' });
  });

  document.getElementById('dashboard-branch-stats').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-dash-branch]');
    if (!btn) return;
    openMachinesDashboardFromIssue({ branch: btn.dataset.dashBranch || 'ALL' });
  });

  document
    .getElementById('record-branch')
    .addEventListener('change', syncRecordDepartmentField);
  document
    .getElementById('record-branch')
    .addEventListener('input', syncRecordDepartmentField);

  document
    .getElementById('form-inline-machine-issue')
    .addEventListener('submit', handleInlineIssueSubmit);

  // Machine Issues filters, date range & export
  document.getElementById('btn-inv-my-issues').addEventListener('click', () => {
    if (!officerSession?.name) return;
    const invOfficer = document.getElementById('inv-officer-filter');
    if (!invOfficer) return;
    const nextVal = invOfficer.value === 'MY_ISSUES' ? 'ALL' : 'MY_ISSUES';
    invOfficer.value = nextVal;
    issueMyIssuesOnly = nextVal === 'MY_ISSUES';
    renderInventoryView();
  });

  [
    'inv-branch-filter',
    'inv-officer-filter',
    'inv-date-from',
    'inv-date-to',
    'inv-search-input',
    'inv-type-filter',
    'inv-issue-status-filter'
  ].forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    const evt = id === 'inv-branch-filter'
      ? 'change'
      : el.tagName === 'INPUT' && el.type !== 'date'
      ? 'input'
      : 'change';
    el.addEventListener(evt, () => {
      if (id === 'inv-branch-filter') {
        const branchVal = getBranchFilterValue('inv-branch-filter');
        const issueBranch = document.getElementById('issue-branch-filter');
        if (issueBranch) setBranchFilterValue('issue-branch-filter', branchVal);
      } else if (id === 'inv-officer-filter') {
        issueMyIssuesOnly = el.value === 'MY_ISSUES';
      }
      renderInventoryView();
    });
  });

  document.getElementById('btn-export-machines').addEventListener('click', exportMachinesCsv);

  // Delegated stage-specific officer actions
  document.querySelector('.workspace').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-action]');
    if (!btn) return;

    const action = btn.dataset.action;
    if (action === 'add-to-progress') {
      handleAddToProgress(btn.dataset.issueId);
    } else if (action === 'open-dispatch') {
      openDispatchModal(btn.dataset.issueId);
    }
  });

  // Home Login Page & IT Support Officer Account controls
  document.getElementById('form-home-login').addEventListener('submit', handleHomeLoginSubmit);
  document.getElementById('btn-officer-account').addEventListener('click', openOfficerAccountModal);
  document.getElementById('mobile-btn-officer-account').addEventListener('click', openOfficerAccountModal);
  document.getElementById('btn-form-officer-login').addEventListener('click', openOfficerAccountModal);
  document.getElementById('btn-officer-signout').addEventListener('click', handleOfficerSignOut);

  document.querySelectorAll('[data-toggle-pw]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const target = document.getElementById(btn.dataset.togglePw);
      if (!target) return;
      const show = target.type === 'password';
      target.type = show ? 'text' : 'password';
      btn.textContent = show ? 'Hide' : 'Show';
    });
  });

  // Dispatch modal form & close controls
  document.getElementById('form-dispatch-issue').addEventListener('submit', handleDispatchSubmit);

  document.querySelectorAll('.close-modal').forEach((btn) => {
    btn.addEventListener('click', closeAllModals);
  });

  document.querySelectorAll('.modal-backdrop').forEach((backdrop) => {
    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop) closeAllModals();
    });
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeAllModals();
    }
  });

  renderOfficerSessionUI();
  restoreOfficerSession().catch((error) => {
    showHomeLoginError(`Unable to connect to the server: ${error.message}`);
  });
}

init();
/* ADB IT Support Manager browser application.
 * Handles authentication, issue forms, status transitions, filtering, and CSV export.
 * Data is loaded and saved through the Django JSON API; no client-side database is used.
 */

