import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useAdminProxy } from './useAdminProxy'

const TOKEN_KEY = 'aimarket-admin'

const LEDGER_KINDS = { topup: 'ЮKassa', credit: 'Админка', spend: 'Расход', adjust: 'Сверка' }

const REFERRAL_ERROR_MESSAGES = {
  exists: 'Такой токен уже есть.',
  format: 'Только латиница, цифры и _.',
  reserved: 'Этот токен зарезервирован системой.',
  system: 'Системный токен нельзя удалить.',
  'user-link': 'Токен пользователя нельзя удалить или переместить.',
  empty: 'Введите токен.',
  long: 'Не длиннее 64 символов.',
}

const GROUP_ERROR_MESSAGES = {
  exists: 'Такая группа уже есть.',
  format: 'Недопустимое название.',
  empty: 'Введите название.',
  long: 'Не длиннее 64 символов.',
}

export function rub(value, digits = 2) {
  return Number(value || 0).toFixed(digits) + ' ₽'
}

export function usd(value) {
  return '$' + Number(value).toFixed(2)
}

export function usd4(value) {
  return '$' + Number(value).toFixed(4)
}

// Расход: API-$ (что списано с клиента) и реальные $ кабинета router.cheap.
export function usdApiReal(api, real) {
  const apiLabel = usd4(api || 0)
  if (real === undefined || real === null) return apiLabel
  const realLabel = usd4(real)
  return realLabel === apiLabel ? apiLabel : `${apiLabel} · ${realLabel} real`
}

export function shortDate(value) {
  if (!value) return '—'
  const moment = new Date(value)
  if (Number.isNaN(moment.getTime())) return '—'
  return moment.toLocaleDateString('ru-RU')
}

export function conversion(value, visits) {
  if (!visits) return '—'
  return Number(value || 0).toFixed(1).replace('.0', '') + '%'
}

export function person(row) {
  const name = row.first_name || ''
  let user = ''
  if (row.username) user = '@' + row.username
  else if (row.telegram_id) user = String(row.telegram_id)
  else user = row.email || 'сайт'
  return (name + ' ' + user).trim()
}

export function statusBadgeClass(status) {
  const value = String(status || '').toLowerCase()
  if (value === 'paid') return 'ok'
  if (value === 'awaiting_supplier') return 'bad'
  if (value === 'pending') return 'warn'
  if (value === 'failed' || value === 'rejected' || value === 'blocked') return 'bad'
  return 'neutral'
}

export function topupStatusLabel(status) {
  const labels = {
    pending: 'Ожидает оплаты',
    awaiting_supplier: 'Ждёт поставщика',
    paid: 'Зачислен',
    failed: 'Ошибка',
    rejected: 'Отклонён',
  }
  return labels[String(status || '').toLowerCase()] || status || '—'
}

function referralErrorText(code) {
  return REFERRAL_ERROR_MESSAGES[code] || code || 'error'
}

function groupErrorText(code) {
  return GROUP_ERROR_MESSAGES[code] || code || 'error'
}

function aggregateReferralStats(items) {
  const stats = { visits: 0, offers_accepted: 0, payments: 0, payers: 0, topup_rub: 0, topup_usd: 0 }
  for (const item of items) {
    stats.visits += Number(item.visits || 0)
    stats.offers_accepted += Number(item.offers_accepted || 0)
    stats.payments += Number(item.payments || 0)
    stats.payers += Number(item.payers || 0)
    stats.topup_rub += Number(item.topup_rub || 0)
    stats.topup_usd += Number(item.topup_usd || 0)
  }
  stats.payment_conversion = stats.visits > 0
    ? Math.round(stats.payers / stats.visits * 1000) / 10
    : 0
  return stats
}

function niceCeil(value) {
  if (!value || value <= 0) return 1
  const exp = 10 ** Math.floor(Math.log10(value))
  const n = value / exp
  const nice = n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10
  return nice * exp
}

function dayLabel(iso) {
  if (!iso) return '—'
  const parts = String(iso).slice(0, 10).split('-')
  if (parts.length !== 3) return String(iso).slice(5)
  return `${parts[2]}.${parts[1]}`
}

function buildChartSeries(rows, {
  valueKey,
  formatValue,
  detail = () => '',
  formatTick = formatValue,
}) {
  const values = rows.map((row) => Number(row[valueKey]) || 0)
  const rawMax = Math.max(...values, 0)
  const max = niceCeil(rawMax)
  const step = rows.length > 40 ? 14 : rows.length > 14 ? 5 : 1
  const total = values.reduce((sum, value) => sum + value, 0)
  const tickRatios = max <= 2 ? [1, 0.5, 0] : [1, 0.75, 0.5, 0.25, 0]
  const ticks = tickRatios.map((ratio) => ({
    ratio,
    label: formatTick(max * ratio),
  }))
  const bars = rows.map((row, index) => {
    const value = Number(row[valueKey]) || 0
    return {
      day: row.day,
      value,
      empty: value <= 0,
      heightRatio: max > 0 ? value / max : 0,
      showLabel: index % step === 0 || index === rows.length - 1,
      label: dayLabel(row.day),
      dayLabel: dayLabel(row.day),
      display: formatValue(value),
      detail: detail(row, value),
      title: `${dayLabel(row.day)}: ${formatValue(value)}`,
    }
  })
  return { bars, ticks, total, max }
}

export function useAdminPanel() {
  // checking — есть токен, грузим данные; guest — форма входа; in — панель.
  const authPhase = ref(sessionStorage.getItem(TOKEN_KEY) ? 'checking' : 'guest')
  const isLoggedIn = computed(() => authPhase.value === 'in')
  const password = ref('')
  const loginError = ref('')
  const bootError = ref('')
  const loggingIn = ref(false)

  const activeTab = ref('analytics')
  const period = ref(30)

  const settingsForm = reactive({
    public_base_url: '',
    usd_price_rub: '',
    supplier_usd_price_rub: '',
    supplier_api_usd_rate: '1',
    min_topup_usd: '',
    referral_bonus_percent: '',
    offer_date: '',
    offer_email: '',
    support_username: '',
    support_telegram_chat_id: '',
  })
  const bonusTiers = ref([])
  const mailEnabled = ref(false)
  const mailMissing = ref([])

  function addBonusTier() {
    bonusTiers.value.push({ min_usd: '', percent: '' })
  }

  function removeBonusTier(index) {
    bonusTiers.value.splice(index, 1)
  }
  const rootKey = ref('')
  const rootHint = ref('')
  const supplierBalance = ref(null)
  const supplierBalanceReal = ref(null)
  const saveStatus = ref('')
  const saveStatusIsError = ref(false)
  const ensureWalletChargeBusy = ref(false)
  const ensureWalletChargeStatus = ref('')
  const ensureWalletChargeIsError = ref(false)
  const syncKeysBusy = ref(false)
  const syncKeysStatus = ref('')
  const syncKeysIsError = ref(false)

  const balances = ref(null)
  const balancesLoading = ref(false)
  const balancesSyncing = ref(false)
  const balancesError = ref('')
  const balancesFilter = ref('problems')
  const balancesSearch = ref('')
  const balancesLoadedAt = ref('')

  const kpiGroups = ref([])
  const revenueChart = ref({ bars: [], ticks: [], totalLabel: '', subtitle: '' })
  const spendChart = ref({ bars: [], ticks: [], totalLabel: '', subtitle: '' })
  const usersChart = ref({ bars: [], ticks: [], totalLabel: '', subtitle: '' })
  const models = ref([])
  const spenders = ref([])
  const payers = ref([])
  const paymentStatuses = ref([])
  const recentRequests = ref([])

  const ledgerCheckCards = ref([])
  const ledgerItems = ref([])
  const ledgerSearch = ref('')
  const ledgerKindFilter = ref('')
  const ledgerUserFilter = ref('')
  const ledgerLoading = ref(false)
  const ledgerModalOpen = ref(false)
  const ledgerForm = reactive({
    user_id: '',
    kind: 'credit',
    amount_usd: '',
    amount_rub: '',
    note: '',
    occurred_at: '',
  })
  const ledgerError = ref('')
  const ledgerUserOptions = ref([])

  const topups = ref([])
  const awaitingSupplierCount = ref(0)
  const topupSettleBusy = ref({})
  const topupSettleError = ref('')

  const users = ref([])
  const usersSearch = ref('')
  const userCredits = reactive({})
  const userCreditBusy = reactive({})
  const userCreditError = reactive({})
  const userDetailId = ref(null)
  const userDetail = ref(null)
  const userDetailLoading = ref(false)
  const userDetailError = ref('')
  const userDetailPeriod = ref(30)
  const userLedgerSearch = ref('')
  const userLedgerKind = ref('')
  const userDetailSpendChart = ref({ bars: [], ticks: [], totalLabel: '', subtitle: '' })
  const userDetailActiveKey = computed(() => {
    const keys = userDetail.value?.keys || []
    return keys.find((key) => key.active) || keys[0] || null
  })

  const filteredUsers = computed(() => {
    const q = usersSearch.value.trim().toLowerCase()
    if (!q) return users.value
    return users.value.filter((item) => {
      const hay = [
        person(item),
        item.email || '',
        item.username || '',
        item.first_name || '',
        String(item.id || ''),
        String(item.telegram_id || ''),
        item.key_prefix || '',
        item.channel || '',
      ]
        .join(' ')
        .toLowerCase()
      return hay.includes(q)
    })
  })

  const referralBot = ref('')
  const referralSiteBase = ref('')
  const referralGroups = ref([])
  const referralItems = ref([])
  const referralShowUserTokens = ref(false)
  const referralExpandedIds = ref([])
  const referralExpandInitialized = ref(false)
  const referralModalOpen = ref(false)
  const referralToken = ref('')
  const referralGroupId = ref('')
  const referralError = ref('')
  const groupName = ref('')
  const groupError = ref('')
  const copiedReferralIds = ref({})
  const copiedUserKeys = ref({})
  const userKeyCopyBusy = ref({})

  const supportThreads = ref([])
  const supportWaiting = ref(0)
  const supportFilterWaiting = ref(false)
  const supportActiveId = ref(null)
  const supportUser = ref(null)
  const supportMessages = ref([])
  const supportDraft = ref('')
  const supportError = ref('')
  const supportSending = ref(false)
  const supportFiles = ref([])
  const supportLoading = ref(false)
  let supportPollTimer = null
  let supportThreadSeq = 0

  const emails = ref([])
  const emailsFailedCount = ref(0)
  const emailsFilter = ref('all')
  const emailsLoading = ref(false)
  const emailsError = ref('')
  const emailRetryBusy = ref({})

  const financeSummary = ref(null)
  const financeSection = ref('expenses')
  const financeError = ref('')
  const financeSaving = ref(false)
  const financeModal = ref(null)
  const financeExpenseForm = reactive({
    account_id: '',
    category_id: '',
    amount_rub: '',
    note: '',
    occurred_at: '',
  })
  const financeWithdrawalForm = reactive({
    account_id: '',
    category_id: '',
    amount_rub: '',
    note: '',
    occurred_at: '',
  })
  const financeAccountForm = reactive({
    name: '',
    provider_key: '',
    is_default: false,
    note: '',
  })
  const financeDepositForm = reactive({
    account_id: '',
    amount_rub: '',
    note: '',
    occurred_at: '',
  })
  const financeTransferForm = reactive({
    account_id: '',
    counterparty_account_id: '',
    amount_rub: '',
    note: '',
    occurred_at: '',
  })
  const financeCategoryForm = reactive({
    kind: 'expense',
    name: '',
    color: '#6b645b',
  })
  const financeEditExpense = ref(null)
  const creditModal = reactive({
    open: false,
    user: null,
    amount: '',
    date: '',
    error: '',
  })

  function todayDate() {
    const d = new Date()
    const m = String(d.getMonth() + 1).padStart(2, '0')
    const day = String(d.getDate()).padStart(2, '0')
    return `${d.getFullYear()}-${m}-${day}`
  }

  function financeDateOnly(value) {
    if (!value) return '—'
    return String(value).replace('T', ' ').slice(0, 10)
  }

  function defaultAccountId() {
    return financeSummary.value?.default_account_id
      ? String(financeSummary.value.default_account_id)
      : ''
  }

  function firstCategoryId(kind) {
    const list =
      kind === 'withdrawal' ? financeWithdrawalCategories.value : financeExpenseCategories.value
    return list[0] ? String(list[0].id) : ''
  }

  const financeAccounts = computed(() => financeSummary.value?.accounts || [])
  const financeExpenseCategories = computed(() =>
    (financeSummary.value?.categories || []).filter((c) => c.kind === 'expense' && !c.archived),
  )
  const financeWithdrawalCategories = computed(() =>
    (financeSummary.value?.categories || []).filter((c) => c.kind === 'withdrawal' && !c.archived),
  )
  const financeExpenses = computed(() => financeSummary.value?.expenses || [])
  const financeWithdrawals = computed(() => financeSummary.value?.withdrawals || [])
  const financeOperations = computed(() => financeSummary.value?.operations || [])
  const financeProviders = computed(() => financeSummary.value?.providers || [])

  const proxy = useAdminProxy(api, copyText)

  const tabs = computed(() => [
    { id: 'analytics', label: 'Аналитика' },
    { id: 'settings', label: 'Настройки' },
    { id: 'finance', label: 'Финансы' },
    {
      id: 'payments',
      label: awaitingSupplierCount.value > 0
        ? `Платежи (${awaitingSupplierCount.value})`
        : 'Платежи',
    },
    { id: 'ledger', label: 'Транзакции' },
    { id: 'users', label: 'Пользователи' },
    {
      id: 'balances',
      label: balances.value?.counts?.bad > 0
        ? `Балансы (${balances.value.counts.bad})`
        : 'Балансы',
    },
    {
      id: 'emails',
      label: emailsFailedCount.value > 0
        ? `Письма (${emailsFailedCount.value})`
        : 'Письма',
    },
    {
      id: 'support',
      label: supportWaiting.value > 0 ? `Поддержка (${supportWaiting.value})` : 'Поддержка',
    },
    { id: 'referrals', label: 'Рефералы' },
    { id: 'proxy', label: proxy.state?.enabled ? 'Прокси ●' : 'Прокси' },
  ])

  const periodOptions = [
    { days: 7, label: '7 дней' },
    { days: 30, label: '30 дней' },
    { days: 90, label: '90 дней' },
  ]

  const ledgerKindOptions = [
    { value: 'credit', label: 'Админка' },
    { value: 'spend', label: 'Расход' },
    { value: 'adjust', label: 'Сверка' },
    { value: 'topup', label: 'ЮKassa' },
  ]

  const supplierApiDisplay = computed(() => {
    if (supplierBalance.value == null) return '—'
    return '$' + Number(supplierBalance.value).toFixed(2)
  })

  const supplierRealDisplay = computed(() => {
    if (supplierBalanceReal.value == null) return '—'
    return '$' + Number(supplierBalanceReal.value).toFixed(2)
  })

  const supplierDisplay = computed(() => {
    if (supplierBalance.value == null && supplierBalanceReal.value == null) return '—'
    const api = supplierApiDisplay.value
    const real = supplierRealDisplay.value
    if (api === real) return api + ' API'
    return api + ' API · ' + real + ' real'
  })

  const referralCampaignItems = computed(() =>
    referralItems.value.filter((item) => !item.is_user),
  )
  const referralUserItems = computed(() =>
    referralItems.value.filter((item) => item.is_user),
  )

  const referralRows = computed(() => {
    const rows = []
    const campaignItems = referralCampaignItems.value
    const userItems = referralShowUserTokens.value ? referralUserItems.value : []
    if (!referralGroups.value.length && !campaignItems.length && !userItems.length) {
      return [{ type: 'empty' }]
    }

    const grouped = new Map(referralGroups.value.map((group) => [group.id, []]))
    const ungrouped = []
    for (const item of campaignItems) {
      if (item.group_id && grouped.has(item.group_id)) grouped.get(item.group_id).push(item)
      else ungrouped.push(item)
    }

    for (const group of referralGroups.value) {
      const items = grouped.get(group.id) || []
      const expanded = referralExpandedIds.value.includes(group.id)
      rows.push({
        type: 'group',
        group,
        count: items.length,
        stats: aggregateReferralStats(items),
        expanded,
      })
      if (expanded) {
        for (const item of items) {
          rows.push({ type: 'token', item, groupId: group.id })
        }
      }
    }

    if (ungrouped.length) {
      rows.push({
        type: 'section',
        title: 'Без группы',
        stats: aggregateReferralStats(ungrouped),
      })
      for (const item of ungrouped) {
        rows.push({ type: 'token', item, groupId: null })
      }
    }

    if (userItems.length) {
      rows.push({
        type: 'section',
        title: 'Пользователи',
        stats: aggregateReferralStats(userItems),
      })
      for (const item of userItems) {
        rows.push({ type: 'token', item, groupId: null })
      }
    }

    return rows
  })

  function authHeaders(json = true) {
    const headers = {
      Authorization: 'Bearer ' + sessionStorage.getItem(TOKEN_KEY),
    }
    if (json) headers['Content-Type'] = 'application/json'
    return headers
  }

  async function api(path, options = {}) {
    const isForm = typeof FormData !== 'undefined' && options.body instanceof FormData
    const response = await fetch(path, {
      ...options,
      cache: 'no-store',
      headers: { ...authHeaders(!isForm), ...options.headers },
    })
    if (response.status === 401) {
      sessionStorage.removeItem(TOKEN_KEY)
      showLogin()
      throw new Error('unauthorized')
    }
    const body = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(body.detail || 'error')
    return body
  }

  function showLogin() {
    sessionStorage.removeItem(TOKEN_KEY)
    authPhase.value = 'guest'
    bootError.value = ''
  }

  function logout() {
    stopSupportPoll()
    showLogin()
    password.value = ''
    loginError.value = ''
  }

  function referralTelegramUrl(token) {
    if (!referralBot.value) return ''
    return 'https://t.me/' + referralBot.value + '?start=' + encodeURIComponent(token)
  }

  function referralSiteUrl(token) {
    if (!referralSiteBase.value) return ''
    return referralSiteBase.value + '/?ref=' + encodeURIComponent(token)
  }

  function referralTopupText(stats) {
    return rub(stats.topup_rub || 0) + ' · ' + usd(stats.topup_usd || 0)
  }

  function renderLedgerCheck(check) {
    const balanceDiff = Number(check.balance_diff_usd || 0)
    const payDiff = Number(check.payments_diff_usd || 0)
    const payDiffRub = Number(check.payments_diff_rub || 0)
    const bonusUsd = Number(check.payments_bonus_usd || 0)
    ledgerCheckCards.value = [
      { label: 'Балансы клиентов', value: usd4(check.balances_usd || 0), ok: true, tone: 'neutral' },
      { label: 'Журнал', value: usd4(check.ledger_net_usd || 0), ok: true, tone: 'neutral' },
      {
        label: 'Сверка балансов',
        value: check.balance_ok ? 'OK' : usd4(balanceDiff),
        ok: !!check.balance_ok,
        tone: check.balance_ok ? 'ok' : 'bad',
      },
      {
        label: 'Оплачено',
        value: usd(check.payments_usd || 0) + ' · ' + rub(check.payments_rub || 0),
        hint: bonusUsd > 0 ? '+' + usd(bonusUsd) + ' бонус' : '',
        ok: true,
        tone: 'neutral',
      },
      {
        label: 'ЮKassa в журнале',
        value: usd(check.ledger_topup_usd || 0) + ' · ' + rub(check.ledger_topup_rub || 0),
        ok: true,
        tone: 'neutral',
      },
      {
        label: 'Сверка платежей',
        value: check.payments_ok ? 'OK' : usd4(payDiff) + ' · ' + rub(payDiffRub),
        ok: !!check.payments_ok,
        tone: check.payments_ok ? 'ok' : 'bad',
      },
    ]
  }

  const filteredLedgerItems = computed(() => ledgerItems.value)

  const filteredUserLedger = computed(() => {
    const rows = userDetail.value?.ledger || []
    const kind = userLedgerKind.value
    const q = userLedgerSearch.value.trim().toLowerCase()
    return rows.filter((item) => {
      if (kind && item.kind !== kind) return false
      if (!q) return true
      const hay = [
        ledgerKindLabel(item.kind),
        item.note || '',
        ledgerAmountText(item),
        formatRecentAt(item.created_at),
        String(item.id || ''),
      ]
        .join(' ')
        .toLowerCase()
      return hay.includes(q)
    })
  })

  async function loadLedger() {
    ledgerLoading.value = true
    try {
      const params = new URLSearchParams()
      params.set('limit', '5000')
      if (ledgerKindFilter.value) params.set('kind', ledgerKindFilter.value)
      if (ledgerUserFilter.value) params.set('user_id', String(ledgerUserFilter.value))
      if (ledgerSearch.value.trim()) params.set('q', ledgerSearch.value.trim())
      const ledger = await api('/api/admin/ledger?' + params.toString())
      renderLedgerCheck(ledger.check || {})
      ledgerItems.value = ledger.items
    } finally {
      ledgerLoading.value = false
    }
  }

  let ledgerSearchTimer = 0
  function onLedgerSearchInput() {
    clearTimeout(ledgerSearchTimer)
    ledgerSearchTimer = window.setTimeout(() => {
      loadLedger().catch(() => {})
    }, 280)
  }

  function setLedgerKindFilter(kind) {
    ledgerKindFilter.value = kind
    loadLedger().catch(() => {})
  }

  function setLedgerUserFilter(userId) {
    ledgerUserFilter.value = userId ? String(userId) : ''
    loadLedger().catch(() => {})
  }

  function openBalanceUser(userId) {
    setTab('users')
    openUserDetail(userId)
  }

  function openUserLedger(userId) {
    ledgerUserFilter.value = String(userId)
    ledgerKindFilter.value = ''
    ledgerSearch.value = ''
    activeTab.value = 'ledger'
    loadLedger().catch(() => {})
  }

  function ledgerKindLabel(kind) {
    return LEDGER_KINDS[kind] || kind
  }

  function ledgerKindClass(kind) {
    return ({
      topup: 'kind-topup',
      credit: 'kind-credit',
      spend: 'kind-spend',
      adjust: 'kind-adjust',
    })[kind] || 'kind-credit'
  }

  function ledgerAmountClass(item) {
    const value = Number(item.amount_usd)
    if (Math.abs(value) < 0.00005) return 'amt-zero'
    if (item.kind === 'spend' || value < 0) return 'amt-out'
    return 'amt-in'
  }

  function ledgerAmountUsd(item) {
    const value = Number(item.amount_usd)
    if (Math.abs(value) < 0.00005) return '$0.00'
    const sign = item.kind === 'spend' || value < 0 ? '−' : '+'
    return sign + '$' + Math.abs(value).toFixed(2)
  }

  function ledgerAmountRub(item) {
    if (item.kind !== 'topup') return ''
    const rubles = Number(item.amount_rub || 0)
    if (!rubles) return ''
    return rubles.toFixed(2) + ' ₽'
  }

  function ledgerAmountText(item) {
    const usdPart = ledgerAmountUsd(item)
    const rubPart = ledgerAmountRub(item)
    return rubPart ? usdPart + ' · ' + rubPart : usdPart
  }

  function ledgerNoteText(item) {
    const note = String(item.note || '').trim()
    if (!note) return ''
    if (item.kind === 'topup') {
      return note.replace(/^юkassa\s+/i, '').trim()
    }
    return note
  }

  function formatRecentAt(at) {
    if (!at) return '—'
    return String(at).replace('T', ' ').slice(0, 16)
  }

  async function loadAnalytics() {
    const data = await api('/api/admin/analytics?days=' + period.value)
    const supplierApi = data.supplier_balance_usd == null ? '—' : usd(data.supplier_balance_usd)
    const supplierReal = data.supplier_balance_real_usd == null ? '—' : usd(data.supplier_balance_real_usd)
    const supplier =
      supplierApi === '—' && supplierReal === '—'
        ? '—'
        : supplierApi === supplierReal
          ? `${supplierApi} API`
          : `${supplierApi} API · ${supplierReal} real`
    const spendPeriod = (data.spend_by_day || []).reduce((sum, row) => sum + Number(row.usd || 0), 0)
    const spendPeriodReal = (data.spend_by_day || []).reduce(
      (sum, row) => sum + Number(row.real_usd ?? row.usd ?? 0),
      0,
    )
    const requestsPeriod = (data.spend_by_day || []).reduce((sum, row) => sum + Number(row.requests || 0), 0)

    kpiGroups.value = [
      {
        title: 'Деньги',
        cards: [
          { label: 'Выручка сегодня', value: rub(data.revenue_today_rub) },
          { label: 'Выручка за период', value: rub(data.revenue_rub) },
          { label: 'Зачислено лимита', value: usd(data.revenue_usd) },
          { label: 'Средний чек', value: rub(data.average_check_rub) },
          { label: 'Оплат', value: `${data.payments_paid} / ${data.payments}` },
          { label: 'Платящих', value: String(data.paying_users) },
        ],
      },
      {
        title: 'Расход',
        cards: [
          { label: 'Расход сегодня', value: usdApiReal(data.spend_today_usd, data.spend_today_real_usd) },
          { label: 'Расход за период', value: usdApiReal(spendPeriod, spendPeriodReal) },
          { label: 'Запросов сегодня', value: String(data.requests_today) },
          { label: 'Запросов за период', value: String(requestsPeriod) },
          { label: 'Балансы клиентов', value: usd(data.customer_balance_usd) },
          { label: 'Поставщик', value: supplier },
        ],
      },
      {
        title: 'Пользователи',
        cards: [
          { label: 'Всего', value: String(data.users) },
          { label: 'Новые за период', value: String(data.users_new) },
          { label: 'Приняли оферту', value: String(data.users_accepted) },
          { label: 'Активные ключи', value: String(data.keys_active) },
        ],
      },
    ]

    const revenueSeries = buildChartSeries(data.revenue_by_day || [], {
      valueKey: 'rub',
      formatValue: (value) => rub(value),
      formatTick: (value) => (value >= 1000 ? `${Math.round(value / 1000)}k ₽` : rub(value, value >= 100 ? 0 : 2)),
      detail: (row) => {
        const payments = Number(row.payments || 0)
        return payments ? `${payments} опл. · ${usd(row.usd)}` : usd(row.usd)
      },
    })
    revenueChart.value = {
      bars: revenueSeries.bars,
      ticks: revenueSeries.ticks,
      totalLabel: rub(revenueSeries.total),
      subtitle: 'Оплаченные пополнения, ₽',
    }

    const spendSeries = buildChartSeries(data.spend_by_day || [], {
      valueKey: 'usd',
      formatValue: (value) => usd4(value),
      formatTick: (value) => (value >= 1 ? usd(value) : usd4(value)),
      detail: (row) => {
        const requests = Number(row.requests || 0)
        return requests ? `${requests} запр.` : ''
      },
    })
    spendChart.value = {
      bars: spendSeries.bars,
      ticks: spendSeries.ticks,
      totalLabel: usd4(spendSeries.total),
      subtitle: 'Списания с балансов клиентов',
    }

    const usersSeries = buildChartSeries(data.users_by_day || [], {
      valueKey: 'users',
      formatValue: (value) => String(Math.round(value)),
      formatTick: (value) => String(Math.round(value)),
      detail: () => 'новых аккаунтов',
    })
    usersChart.value = {
      bars: usersSeries.bars,
      ticks: usersSeries.ticks,
      totalLabel: String(Math.round(usersSeries.total)),
      subtitle: 'Регистрации (сайт + бот)',
    }

    models.value = data.models
    spenders.value = data.spenders
    payers.value = data.payers
    paymentStatuses.value = data.statuses
    recentRequests.value = data.recent
  }

  async function loadReferrals() {
    const data = await api('/api/admin/referrals')
    referralBot.value = data.bot_username || ''
    referralSiteBase.value = String(data.public_base_url || '').replace(/\/+$/, '')
    referralGroups.value = data.groups || []
    referralItems.value = data.items || []

    const groupIds = new Set(referralGroups.value.map((group) => group.id))
    referralExpandedIds.value = referralExpandedIds.value.filter((id) => groupIds.has(id))

    if (!referralExpandInitialized.value) {
      referralExpandedIds.value = []
      referralExpandInitialized.value = true
    }
  }

  async function load() {
    const settings = await api('/api/admin/settings')
    settingsForm.public_base_url = settings.public_base_url || ''
    settingsForm.usd_price_rub = settings.usd_price_rub || ''
    settingsForm.supplier_usd_price_rub = settings.supplier_usd_price_rub || ''
    settingsForm.supplier_api_usd_rate = settings.supplier_api_usd_rate || '1'
    settingsForm.min_topup_usd = settings.min_topup_usd || ''
    settingsForm.referral_bonus_percent = settings.referral_bonus_percent || ''
    bonusTiers.value = (settings.topup_bonuses || []).map((tier) => ({
      min_usd: String(tier.min_usd),
      percent: String(tier.percent),
    }))
    mailEnabled.value = Boolean(settings.mail_enabled)
    mailMissing.value = Array.isArray(settings.mail_missing) ? settings.mail_missing : []
    settingsForm.offer_date = settings.offer_date || ''
    settingsForm.offer_email = settings.offer_email || ''
    settingsForm.support_username = settings.support_username || ''
    settingsForm.support_telegram_chat_id = settings.support_telegram_chat_id || ''
    rootKey.value = ''
    rootHint.value = settings.router_root_key_set
      ? 'Задан · …' + settings.router_root_key_hint
      : 'Ключ не задан'
    supplierBalance.value = settings.supplier_balance_usd
    supplierBalanceReal.value = settings.supplier_balance_real_usd

    await loadLedger()

    const topupsData = await api('/api/admin/topups')
    topups.value = topupsData.items
    awaitingSupplierCount.value = Number(topupsData.awaiting_supplier_count || 0)

    const selectedUser = ledgerForm.user_id
    const usersData = await api('/api/admin/users')
    ledgerUserOptions.value = usersData.items
    if (selectedUser) ledgerForm.user_id = selectedUser
    users.value = usersData.items

    await loadReferrals()
    await loadAnalytics()
    await loadSupportThreads()
    await loadEmails()
    authPhase.value = 'in'
    bootError.value = ''
  }

  async function login() {
    loginError.value = ''
    loggingIn.value = true
    try {
      const response = await fetch('/api/admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password: password.value }),
      })
      const body = await response.json().catch(() => ({}))
      if (!response.ok) {
        loginError.value = 'Неверный пароль'
        return
      }
      sessionStorage.setItem(TOKEN_KEY, body.token)
      password.value = ''
      authPhase.value = 'checking'
      await load()
    } catch {
      loginError.value = 'Не удалось войти. Проверьте сеть и попробуйте снова.'
    } finally {
      loggingIn.value = false
    }
  }

  function applyFinanceSummary(summary) {
    financeSummary.value = summary || null
  }

  function openFinanceModal(type) {
    financeError.value = ''
    const today = todayDate()
    const account = defaultAccountId()
    if (type === 'expense') {
      financeExpenseForm.account_id = account
      financeExpenseForm.category_id = firstCategoryId('expense')
      financeExpenseForm.amount_rub = ''
      financeExpenseForm.note = ''
      financeExpenseForm.occurred_at = today
      financeEditExpense.value = null
    } else if (type === 'withdrawal') {
      financeWithdrawalForm.account_id = account
      financeWithdrawalForm.category_id = firstCategoryId('withdrawal')
      financeWithdrawalForm.amount_rub = ''
      financeWithdrawalForm.note = ''
      financeWithdrawalForm.occurred_at = today
    } else if (type === 'account') {
      financeAccountForm.name = ''
      financeAccountForm.provider_key = ''
      financeAccountForm.is_default = !financeAccounts.value.length
      financeAccountForm.note = ''
    } else if (type === 'deposit') {
      financeDepositForm.account_id = account
      financeDepositForm.amount_rub = ''
      financeDepositForm.note = ''
      financeDepositForm.occurred_at = today
    } else if (type === 'transfer') {
      financeTransferForm.account_id = account
      financeTransferForm.counterparty_account_id = ''
      financeTransferForm.amount_rub = ''
      financeTransferForm.note = ''
      financeTransferForm.occurred_at = today
    } else if (type === 'category') {
      financeCategoryForm.kind = financeSection.value === 'withdrawals' ? 'withdrawal' : 'expense'
      financeCategoryForm.name = ''
      financeCategoryForm.color = '#6b645b'
    }
    financeModal.value = type
  }

  function closeFinanceModal() {
    financeModal.value = null
    financeEditExpense.value = null
    financeError.value = ''
  }

  async function loadFinance() {
    financeError.value = ''
    try {
      applyFinanceSummary(await api('/api/admin/finance'))
    } catch (error) {
      financeError.value = error.message || 'error'
    }
  }

  async function financeRequest(path, options = {}) {
    financeSaving.value = true
    financeError.value = ''
    try {
      const data = await api(path, options)
      if (data.summary) applyFinanceSummary(data.summary)
      else await loadFinance()
      return data
    } catch (error) {
      financeError.value = error.message || 'error'
      throw error
    } finally {
      financeSaving.value = false
    }
  }

  async function addFinanceExpense() {
    const amount = Number(String(financeExpenseForm.amount_rub).replace(',', '.'))
    if (!amount || !financeExpenseForm.account_id) {
      financeError.value = 'Укажите счёт и сумму'
      return
    }
    try {
      await financeRequest('/api/admin/finance/operations', {
        method: 'POST',
        body: JSON.stringify({
          kind: 'expense',
          account_id: Number(financeExpenseForm.account_id),
          category_id: financeExpenseForm.category_id ? Number(financeExpenseForm.category_id) : null,
          amount_rub: amount,
          note: financeExpenseForm.note,
          occurred_at: financeExpenseForm.occurred_at || '',
        }),
      })
      financeExpenseForm.amount_rub = ''
      financeExpenseForm.note = ''
      closeFinanceModal()
    } catch {
      /* shown */
    }
  }

  async function saveFinanceExpenseEdit() {
    const item = financeEditExpense.value
    if (!item) return
    const amount = Number(String(item.amount_rub).replace(',', '.'))
    if (!amount) {
      financeError.value = 'Укажите сумму'
      return
    }
    try {
      await financeRequest('/api/admin/finance/operations/' + item.id, {
        method: 'PUT',
        body: JSON.stringify({
          account_id: Number(item.account_id),
          category_id: item.category_id ? Number(item.category_id) : null,
          clear_category: !item.category_id,
          amount_rub: amount,
          note: item.note || '',
          occurred_at: item.occurred_at || '',
        }),
      })
      closeFinanceModal()
    } catch {
      /* shown */
    }
  }

  function startEditExpense(item) {
    financeError.value = ''
    financeEditExpense.value = {
      id: item.id,
      account_id: String(item.account_id),
      category_id: item.category_id ? String(item.category_id) : '',
      amount_rub: String(item.amount_rub),
      note: item.note || '',
      occurred_at: item.occurred_at ? String(item.occurred_at).slice(0, 10) : todayDate(),
    }
    financeModal.value = 'expense-edit'
  }

  async function addFinanceWithdrawal() {
    const amount = Number(String(financeWithdrawalForm.amount_rub).replace(',', '.'))
    if (!amount || !financeWithdrawalForm.account_id) {
      financeError.value = 'Укажите счёт и сумму'
      return
    }
    try {
      await financeRequest('/api/admin/finance/operations', {
        method: 'POST',
        body: JSON.stringify({
          kind: 'withdrawal',
          account_id: Number(financeWithdrawalForm.account_id),
          category_id: financeWithdrawalForm.category_id
            ? Number(financeWithdrawalForm.category_id)
            : null,
          amount_rub: amount,
          note: financeWithdrawalForm.note,
          occurred_at: financeWithdrawalForm.occurred_at || '',
        }),
      })
      financeWithdrawalForm.amount_rub = ''
      financeWithdrawalForm.note = ''
      closeFinanceModal()
    } catch {
      /* shown */
    }
  }

  async function deleteFinanceOperation(id, label = 'операцию') {
    if (!confirm('Удалить ' + label + '?')) return
    try {
      await financeRequest('/api/admin/finance/operations/' + id, { method: 'DELETE' })
      if (financeEditExpense.value?.id === id) closeFinanceModal()
    } catch {
      /* shown */
    }
  }

  async function addFinanceAccount() {
    if (!financeAccountForm.name.trim()) {
      financeError.value = 'Укажите название счёта'
      return
    }
    try {
      await financeRequest('/api/admin/finance/accounts', {
        method: 'POST',
        body: JSON.stringify({
          name: financeAccountForm.name,
          provider_key: financeAccountForm.provider_key || '',
          is_default: !!financeAccountForm.is_default,
          note: financeAccountForm.note,
          import_history: true,
        }),
      })
      closeFinanceModal()
    } catch {
      /* shown */
    }
  }

  async function setDefaultFinanceAccount(account) {
    try {
      await financeRequest('/api/admin/finance/accounts/' + account.id, {
        method: 'PUT',
        body: JSON.stringify({
          name: account.name,
          is_default: true,
          note: account.note || '',
        }),
      })
    } catch {
      /* shown */
    }
  }

  async function deleteFinanceAccount(account) {
    if (!confirm('Удалить счёт «' + account.name + '»?')) return
    try {
      await financeRequest('/api/admin/finance/accounts/' + account.id, { method: 'DELETE' })
    } catch {
      /* shown */
    }
  }

  async function addFinanceDeposit() {
    const amount = Number(String(financeDepositForm.amount_rub).replace(',', '.'))
    if (!amount || !financeDepositForm.account_id) {
      financeError.value = 'Укажите счёт и сумму'
      return
    }
    try {
      await financeRequest('/api/admin/finance/operations', {
        method: 'POST',
        body: JSON.stringify({
          kind: 'deposit',
          account_id: Number(financeDepositForm.account_id),
          amount_rub: amount,
          note: financeDepositForm.note,
          occurred_at: financeDepositForm.occurred_at || '',
        }),
      })
      closeFinanceModal()
    } catch {
      /* shown */
    }
  }

  async function addFinanceTransfer() {
    const amount = Number(String(financeTransferForm.amount_rub).replace(',', '.'))
    if (!amount || !financeTransferForm.account_id || !financeTransferForm.counterparty_account_id) {
      financeError.value = 'Укажите оба счёта и сумму'
      return
    }
    try {
      await financeRequest('/api/admin/finance/operations', {
        method: 'POST',
        body: JSON.stringify({
          kind: 'transfer',
          account_id: Number(financeTransferForm.account_id),
          counterparty_account_id: Number(financeTransferForm.counterparty_account_id),
          amount_rub: amount,
          note: financeTransferForm.note,
          occurred_at: financeTransferForm.occurred_at || '',
        }),
      })
      closeFinanceModal()
    } catch {
      /* shown */
    }
  }

  async function addFinanceCategory() {
    if (!financeCategoryForm.name.trim()) {
      financeError.value = 'Укажите название категории'
      return
    }
    try {
      await financeRequest('/api/admin/finance/categories', {
        method: 'POST',
        body: JSON.stringify({
          kind: financeCategoryForm.kind,
          name: financeCategoryForm.name,
          color: financeCategoryForm.color,
        }),
      })
      closeFinanceModal()
    } catch {
      /* shown */
    }
  }

  async function saveFinanceCategory(cat) {
    try {
      await financeRequest('/api/admin/finance/categories/' + cat.id, {
        method: 'PUT',
        body: JSON.stringify({
          name: cat.name,
          color: cat.color,
          sort_order: cat.sort_order,
        }),
      })
    } catch {
      /* shown */
    }
  }

  async function archiveFinanceCategory(cat) {
    if (!confirm('Скрыть категорию «' + cat.name + '»?')) return
    try {
      await financeRequest('/api/admin/finance/categories/' + cat.id, { method: 'DELETE' })
    } catch {
      /* shown */
    }
  }

  function financeKindClass(kind) {
    return (
      {
        income: 'fin-income',
        expense: 'fin-expense',
        withdrawal: 'fin-withdrawal',
        deposit: 'fin-deposit',
        transfer: 'fin-release',
      }[kind] || 'fin-expense'
    )
  }

  function setTab(tab) {
    activeTab.value = tab
    if (tab === 'support') {
      startSupportPoll()
    } else {
      stopSupportPoll()
    }
    if (tab === 'finance') loadFinance()
    if (tab === 'emails') loadEmails()
    if (tab === 'balances') loadBalances()
    if (tab === 'proxy') proxy.load()
    else proxy.stop()
    if (tab !== 'users') closeUserDetail()
  }

  async function loadEmails() {
    emailsLoading.value = true
    emailsError.value = ''
    try {
      const status = emailsFilter.value === 'all' ? '' : emailsFilter.value
      const data = await api(
        '/api/admin/emails' + (status ? '?status=' + encodeURIComponent(status) : ''),
      )
      emails.value = data.items || []
      emailsFailedCount.value = Number(data.failed_count || 0)
    } catch (err) {
      emailsError.value = err?.message || 'Не удалось загрузить письма'
    } finally {
      emailsLoading.value = false
    }
  }

  async function setEmailsFilter(value) {
    emailsFilter.value = value
    await loadEmails()
  }

  async function retryEmail(item) {
    if (!item?.id || emailRetryBusy.value[item.id]) return
    emailsError.value = ''
    emailRetryBusy.value = { ...emailRetryBusy.value, [item.id]: true }
    try {
      const data = await api('/api/admin/emails/' + item.id + '/retry', { method: 'POST' })
      const updated = data.item
      if (updated) {
        emails.value = emails.value.map((row) => (row.id === updated.id ? updated : row))
      }
      await loadEmails()
    } catch (err) {
      emailsError.value = err?.message || 'Не удалось повторить отправку'
      await loadEmails()
    } finally {
      const next = { ...emailRetryBusy.value }
      delete next[item.id]
      emailRetryBusy.value = next
    }
  }

  function emailStatusLabel(status) {
    return ({ sent: 'Отправлено', failed: 'Ошибка', pending: 'В очереди' }[status] || status)
  }

  function emailStatusClass(status) {
    return ({ sent: 'ok', failed: 'bad', pending: 'warn' }[status] || 'neutral')
  }

  function renderUserDetailCharts(data) {
    const spendSeries = buildChartSeries(data.spend_by_day || [], {
      valueKey: 'usd',
      formatValue: (value) => usd4(value),
      formatTick: (value) => (value >= 1 ? usd(value) : usd4(value)),
      detail: (row) => {
        const requests = Number(row.requests || 0)
        return requests ? `${requests} запр.` : ''
      },
    })
    userDetailSpendChart.value = {
      bars: spendSeries.bars,
      ticks: spendSeries.ticks,
      totalLabel: usd4(spendSeries.total),
      subtitle: `за ${data.days || userDetailPeriod.value} дн.`,
    }
  }

  async function openUserDetail(userOrId) {
    const id = typeof userOrId === 'object' ? Number(userOrId?.id) : Number(userOrId)
    if (!id) return
    userDetailId.value = id
    userDetailError.value = ''
    userDetailLoading.value = true
    userLedgerSearch.value = ''
    userLedgerKind.value = ''
    if (typeof window !== 'undefined') window.scrollTo({ top: 0, behavior: 'smooth' })
    try {
      const data = await api('/api/admin/users/' + id + '?days=' + userDetailPeriod.value)
      userDetail.value = data
      renderUserDetailCharts(data)
    } catch (err) {
      userDetail.value = null
      userDetailError.value = err?.message || 'Не удалось загрузить карточку'
    } finally {
      userDetailLoading.value = false
    }
  }

  function closeUserDetail() {
    userDetailId.value = null
    userDetail.value = null
    userDetailError.value = ''
    userDetailLoading.value = false
    userLedgerSearch.value = ''
    userLedgerKind.value = ''
    userDetailSpendChart.value = { bars: [], ticks: [], totalLabel: '', subtitle: '' }
  }

  async function setUserDetailPeriod(days) {
    userDetailPeriod.value = days
    if (userDetailId.value) await openUserDetail(userDetailId.value)
  }

  function supportPerson(row) {
    if (!row) return '—'
    if (row.kind === 'guest' || row.first_name?.startsWith('Гость')) {
      return row.first_name || `Гость #${row.id}`
    }
    if (row.email) return row.email
    return person(row)
  }

  function supportThreadPath(threadKey) {
    const key = String(threadKey || '')
    const [kind, id] = key.split(':')
    if ((kind !== 'user' && kind !== 'guest') || !id) return ''
    return '/api/admin/support/threads/' + kind + '/' + id
  }

  function supportPreview(text) {
    const value = String(text || '').replace(/\s+/g, ' ').trim()
    if (value.length <= 72) return value
    return value.slice(0, 70) + '…'
  }

  async function loadSupportThreads() {
    try {
      const data = await api(
        '/api/admin/support/threads' + (supportFilterWaiting.value ? '?waiting=true' : ''),
      )
      supportThreads.value = data.items || []
      supportWaiting.value = Number(data.waiting || 0)
    } catch {
      /* сеть */
    }
  }

  function mergeSupportMessages(incoming) {
    const next = Array.isArray(incoming) ? incoming : []
    const known = new Set(next.map((item) => item.id))
    const extra = supportMessages.value.filter((item) => item && item.id != null && !known.has(item.id))
    if (!extra.length) return next
    return [...next, ...extra].sort((a, b) => Number(a.id) - Number(b.id))
  }

  async function openSupportThread(threadKey, { quiet = false } = {}) {
    const path = supportThreadPath(threadKey)
    if (!path) return
    const seq = ++supportThreadSeq
    supportActiveId.value = threadKey
    if (!quiet) {
      supportError.value = ''
      supportLoading.value = true
      clearSupportFiles()
    }
    try {
      const data = await api(path)
      if (seq !== supportThreadSeq || supportActiveId.value !== threadKey) return
      const prevLen = supportMessages.value.length
      const prevLast = supportMessages.value.at(-1)?.id
      const sameThread = supportUser.value
        && supportUser.value.kind === data.kind
        && supportUser.value.id === data.user?.id
      supportUser.value = { ...data.user, kind: data.kind }
      supportMessages.value = sameThread
        ? mergeSupportMessages(data.messages)
        : (data.messages || [])
      const grew = supportMessages.value.length !== prevLen
        || supportMessages.value.at(-1)?.id !== prevLast
      if (!quiet || grew) {
        await nextTick()
        const scroller = document.querySelector('.admin-support-thread')
        if (scroller) scroller.scrollTop = scroller.scrollHeight
      }
    } catch (error) {
      if (seq !== supportThreadSeq) return
      if (!quiet) supportError.value = error.message || 'error'
    } finally {
      if (!quiet && seq === supportThreadSeq) supportLoading.value = false
    }
  }

  function clearSupportFiles() {
    for (const item of supportFiles.value) {
      if (item.url) URL.revokeObjectURL(item.url)
    }
    supportFiles.value = []
  }

  function addSupportFiles(list) {
    const next = [...supportFiles.value]
    for (const file of list || []) {
      if (next.length >= 4) {
        supportError.value = 'Не больше 4 изображений за раз'
        break
      }
      if (!file || !String(file.type || '').startsWith('image/')) {
        supportError.value = 'Нужен файл JPEG, PNG, WEBP или GIF'
        continue
      }
      if (file.size > 8 * 1024 * 1024) {
        supportError.value = 'Файл больше 8 МБ'
        continue
      }
      next.push({
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        file,
        url: URL.createObjectURL(file),
      })
    }
    supportFiles.value = next
  }

  function removeSupportFile(id) {
    const item = supportFiles.value.find((row) => row.id === id)
    if (item?.url) URL.revokeObjectURL(item.url)
    supportFiles.value = supportFiles.value.filter((row) => row.id !== id)
  }

  function supportFileHeaders() {
    return { Authorization: 'Bearer ' + sessionStorage.getItem(TOKEN_KEY) }
  }

  async function sendSupportReply() {
    const body = supportDraft.value.trim()
    const files = supportFiles.value.map((item) => item.file)
    const path = supportThreadPath(supportActiveId.value)
    if ((!body && !files.length) || !path || supportSending.value) return
    supportSending.value = true
    supportError.value = ''
    try {
      let data
      if (files.length) {
        const form = new FormData()
        form.append('body', body)
        for (const file of files) form.append('files', file, file.name || 'image.png')
        data = await api(path + '/reply/media', { method: 'POST', body: form })
      } else {
        data = await api(path + '/reply', {
          method: 'POST',
          body: JSON.stringify({ body }),
        })
      }
      supportMessages.value = [...supportMessages.value, data.message]
      supportDraft.value = ''
      clearSupportFiles()
      await loadSupportThreads()
      await nextTick()
      const scroller = document.querySelector('.admin-support-thread')
      if (scroller) scroller.scrollTop = scroller.scrollHeight
    } catch (error) {
      const labels = {
        message: 'Напишите текст или прикрепите фото',
        long: 'Слишком длинное сообщение',
        image: 'Нужен файл JPEG, PNG, WEBP или GIF',
        'too-big': 'Файл больше 8 МБ',
        'too-many': 'Не больше 4 изображений за раз',
      }
      supportError.value = labels[error.message] || error.message || 'error'
    } finally {
      supportSending.value = false
    }
  }

  function startSupportPoll() {
    stopSupportPoll()
    const tick = () => {
      if (document.visibilityState !== 'visible' || supportSending.value) return
      loadSupportThreads()
      if (supportActiveId.value) openSupportThread(supportActiveId.value, { quiet: true })
    }
    tick()
    supportPollTimer = setInterval(tick, 4000)
  }

  function stopSupportPoll() {
    if (supportPollTimer) {
      clearInterval(supportPollTimer)
      supportPollTimer = null
    }
  }

  async function setPeriod(days) {
    period.value = days
    await loadAnalytics()
  }

  async function ensureWalletChargeOnKeys() {
    ensureWalletChargeStatus.value = ''
    ensureWalletChargeIsError.value = false
    ensureWalletChargeBusy.value = true
    try {
      const result = await api('/api/admin/upstream/keys/ensure-limit-by-wallet-charge', {
        method: 'POST',
        body: '{}',
      })
      const checked = Number(result.checked || 0)
      const updated = Number(result.updated || 0)
      const missing = Number(result.missing || 0)
      const errCount = Number(result.error_count || 0)
      ensureWalletChargeIsError.value = errCount > 0 && updated === 0
      ensureWalletChargeStatus.value =
        `Проверено ${checked}, обновлено ${updated}` +
        (missing ? `, нет у поставщика ${missing}` : '') +
        (errCount ? `, ошибок ${errCount}` : '')
    } catch (error) {
      ensureWalletChargeIsError.value = true
      ensureWalletChargeStatus.value = error.message || 'Не удалось обновить ключи'
    } finally {
      ensureWalletChargeBusy.value = false
    }
  }

  async function loadBalances({ sync = false } = {}) {
    balancesError.value = ''
    if (sync) balancesSyncing.value = true
    balancesLoading.value = true
    try {
      if (sync) await api('/api/admin/upstream/keys/sync', { method: 'POST', body: '{}' })
      balances.value = await api('/api/admin/balances')
      balancesLoadedAt.value = new Date().toLocaleTimeString('ru-RU')
    } catch (err) {
      balancesError.value = err?.message || 'Не удалось загрузить сверку'
    } finally {
      balancesLoading.value = false
      balancesSyncing.value = false
    }
  }

  const balanceCards = computed(() => {
    const data = balances.value
    if (!data) return []
    const t = data.totals || {}
    const c = data.counts || {}
    const rate = Number(data.rate || 1)
    const cards = [
      {
        label: 'Курс API-$',
        value: `1 реальный $ = ${rate} API-$`,
        hint: 'Из настроек. Ключ у поставщика = баланс клиента ÷ курс',
        tone: 'neutral',
      },
      {
        label: 'Ключи в порядке',
        value: `${c.ok || 0} из ${(c.ok || 0) + (c.warn || 0) + (c.bad || 0)}`,
        hint: (c.bad || c.warn)
          ? `Ошибок: ${c.bad || 0}, предупреждений: ${c.warn || 0}`
          : 'Все ключи сходятся с балансами',
        ok: !(c.bad || c.warn),
        tone: c.bad ? 'bad' : c.warn ? 'neutral' : 'ok',
      },
      {
        label: 'Балансы клиентов',
        value: usd4(t.local_usd),
        hint: `Активные ${usd4(t.active_local_usd)} · заморож. ${usd4(t.frozen_local_usd)} · без ключа ${usd4(t.keyless_local_usd)}`,
        tone: 'neutral',
      },
      {
        label: 'На ключах у router.cheap',
        value: `${usd4(t.keys_real_usd)} real`,
        hint: `= ${usd4(t.keys_api_usd)} API-$ (активные балансы ${usd4(t.active_local_usd)})`,
        tone: 'neutral',
      },
    ]
    if (data.cabinet_real_usd == null) {
      cards.push({
        label: 'Кабинет router.cheap',
        value: 'нет данных',
        hint: data.cabinet_error || '',
        tone: 'bad',
      })
    } else {
      const coverage = Number(data.coverage_real_usd || 0)
      cards.push({
        label: 'Кабинет router.cheap',
        value: `${usd4(data.cabinet_real_usd)} real`,
        hint: `= ${usd4(data.cabinet_api_usd)} API-$`,
        tone: 'neutral',
      })
      cards.push({
        label: coverage >= 0 ? 'Запас в кабинете' : 'Не хватает в кабинете',
        value: `${usd4(Math.abs(coverage))} real`,
        hint: `Нужно на все балансы: ${usd4(data.need_real_usd)} real`,
        ok: coverage >= 0,
        tone: coverage >= 0 ? 'ok' : 'bad',
      })
    }
    return cards
  })

  const filteredBalanceItems = computed(() => {
    const items = balances.value?.items || []
    const q = balancesSearch.value.trim().toLowerCase()
    return items.filter((item) => {
      if (balancesFilter.value === 'problems' && item.tone === 'ok') return false
      if (balancesFilter.value === 'active' && (item.frozen || item.local_usd <= 0)) return false
      if (!q) return true
      return `${item.person} ${item.user_id} ${item.prefix}`.toLowerCase().includes(q)
    })
  })

  async function syncUpstreamKeys() {
    syncKeysStatus.value = ''
    syncKeysIsError.value = false
    syncKeysBusy.value = true
    try {
      await api('/api/admin/upstream/keys/sync', { method: 'POST', body: '{}' })
      syncKeysStatus.value = 'Балансы сверены с лимитами ключей (API-$)'
      await load()
    } catch (error) {
      syncKeysIsError.value = true
      syncKeysStatus.value = error.message || 'Не удалось сверить ключи'
    } finally {
      syncKeysBusy.value = false
    }
  }

  async function saveSettings() {
    saveStatus.value = ''
    saveStatusIsError.value = false
    try {
      await api('/api/admin/settings', {
        method: 'PUT',
        body: JSON.stringify({
          public_base_url: settingsForm.public_base_url,
          usd_price_rub: settingsForm.usd_price_rub,
          supplier_usd_price_rub: settingsForm.supplier_usd_price_rub,
          supplier_api_usd_rate: settingsForm.supplier_api_usd_rate,
          min_topup_usd: settingsForm.min_topup_usd,
          topup_bonuses: bonusTiers.value
            .map((tier) => ({
              min_usd: Number(String(tier.min_usd).replace(',', '.')),
              percent: Number(String(tier.percent).replace(',', '.')),
            }))
            .filter((tier) => tier.min_usd > 0 && tier.percent > 0),
          referral_bonus_percent: settingsForm.referral_bonus_percent,
          offer_date: settingsForm.offer_date,
          offer_email: settingsForm.offer_email,
          support_username: settingsForm.support_username,
          support_telegram_chat_id: settingsForm.support_telegram_chat_id,
          router_root_key: rootKey.value,
        }),
      })
      saveStatusIsError.value = false
      saveStatus.value = 'Сохранено'
      await load()
    } catch (error) {
      saveStatusIsError.value = true
      saveStatus.value = error.message
    }
  }

  function openLedgerModal() {
    ledgerError.value = ''
    ledgerForm.user_id = ''
    ledgerForm.kind = 'credit'
    ledgerForm.amount_usd = ''
    ledgerForm.amount_rub = ''
    ledgerForm.note = ''
    ledgerForm.occurred_at = todayDate()
    ledgerModalOpen.value = true
  }

  function closeLedgerModal() {
    ledgerModalOpen.value = false
    ledgerError.value = ''
  }

  async function addLedgerEntry() {
    ledgerError.value = ''
    const amount = Number(String(ledgerForm.amount_usd).replace(',', '.'))
    const rubles = Number(String(ledgerForm.amount_rub || '0').replace(',', '.')) || 0
    if (!ledgerForm.user_id || !amount) {
      ledgerError.value = 'Выберите клиента и сумму.'
      return
    }
    try {
      await api('/api/admin/ledger', {
        method: 'POST',
        body: JSON.stringify({
          user_id: Number(ledgerForm.user_id),
          kind: ledgerForm.kind,
          amount_usd: amount,
          amount_rub: rubles,
          note: ledgerForm.note,
          occurred_at: ledgerForm.occurred_at || '',
        }),
      })
      closeLedgerModal()
      await load()
    } catch (error) {
      ledgerError.value = error.message === 'duplicate'
        ? 'Такая пометка уже есть.'
        : error.message
    }
  }

  async function deleteLedgerEntry(id) {
    if (!confirm('Удалить запись из журнала?')) return
    try {
      await api('/api/admin/ledger/' + id, { method: 'DELETE' })
      await load()
    } catch (error) {
      alert(error.message)
    }
  }

  function openCreditModal(user) {
    creditModal.open = true
    creditModal.user = user
    creditModal.amount = ''
    creditModal.date = todayDate()
    creditModal.error = ''
  }

  function closeCreditModal() {
    creditModal.open = false
    creditModal.user = null
    creditModal.amount = ''
    creditModal.date = ''
    creditModal.error = ''
  }

  async function submitCreditModal() {
    const user = creditModal.user
    if (!user) return
    const amount = Number(String(creditModal.amount || '').replace(',', '.'))
    if (!amount || Number.isNaN(amount)) {
      creditModal.error = 'Введите сумму (+ или −)'
      return
    }
    if (userCreditBusy[user.id]) return
    userCreditBusy[user.id] = true
    creditModal.error = ''
    try {
      const date = creditModal.date || todayDate()
      const data = await api('/api/admin/users/' + user.id + '/credit', {
        method: 'POST',
        body: JSON.stringify({ amount_usd: amount, note_date: date }),
      })
      const idx = users.value.findIndex((row) => row.id === user.id)
      if (idx >= 0 && data.balance_usd != null) {
        users.value[idx] = { ...users.value[idx], balance_usd: data.balance_usd }
      }
      closeCreditModal()
      if (userDetailId.value === user.id) await openUserDetail(user.id)
    } catch (error) {
      const code = error.message || 'error'
      creditModal.error =
        code === 'supplier'
          ? 'Не хватает лимита у поставщика'
          : code === 'balance'
            ? 'Нечего списывать — баланс уже 0'
            : code === 'empty'
              ? 'Введите ненулевую сумму'
              : code === 'upstream'
                ? 'Ошибка поставщика, попробуйте ещё раз'
                : 'Не удалось изменить баланс'
    } finally {
      userCreditBusy[user.id] = false
    }
  }

  async function unblockUser(user) {
    if (!confirm('Разблокировать ' + person(user) + '?')) return
    try {
      await api('/api/admin/users/' + user.id + '/unblock', { method: 'POST' })
      await load()
      if (userDetailId.value === user.id) await openUserDetail(user.id)
    } catch (error) {
      alert(error.message)
    }
  }

  async function blockUser(user) {
    const reason = prompt('Причина блокировки:', '')
    if (reason === null) return
    if (!confirm('Заблокировать ' + person(user) + '?')) return
    try {
      await api('/api/admin/users/' + user.id + '/block', {
        method: 'POST',
        body: JSON.stringify({ reason: reason.trim() }),
      })
      await load()
      if (userDetailId.value === user.id) await openUserDetail(user.id)
    } catch (error) {
      alert(error.message)
    }
  }

  async function deleteUser(user) {
    if (!confirm('Удалить ' + person(user) + '?')) return
    try {
      await api('/api/admin/users/' + user.id, { method: 'DELETE' })
      if (userDetailId.value === user.id) closeUserDetail()
      await load()
    } catch (error) {
      alert(error.message)
    }
  }

  async function openReferralModal() {
    referralError.value = ''
    referralToken.value = ''
    referralGroupId.value = ''
    referralModalOpen.value = true
    await nextTick()
    document.getElementById('referral-token')?.focus()
  }

  function closeReferralModal() {
    referralModalOpen.value = false
    referralError.value = ''
  }

  async function createReferralGroup() {
    groupError.value = ''
    const name = groupName.value.trim()
    if (!name) {
      groupError.value = groupErrorText('empty')
      return
    }
    try {
      const created = await api('/api/admin/referral-groups', {
        method: 'POST',
        body: JSON.stringify({ name }),
      })
      groupName.value = ''
      if (created && created.id) {
        referralExpandedIds.value = [...referralExpandedIds.value, created.id]
      }
      await loadReferrals()
    } catch (error) {
      groupError.value = groupErrorText(error.message)
    }
  }

  async function createReferral() {
    referralError.value = ''
    const token = referralToken.value.trim()
    if (!token) {
      referralError.value = referralErrorText('empty')
      return
    }
    const payload = { token }
    if (referralGroupId.value) payload.group_id = Number(referralGroupId.value)
    try {
      await api('/api/admin/referrals', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      closeReferralModal()
      await loadReferrals()
    } catch (error) {
      referralError.value = referralErrorText(error.message)
    }
  }

  function toggleReferralGroup(groupId) {
    if (referralExpandedIds.value.includes(groupId)) {
      referralExpandedIds.value = referralExpandedIds.value.filter((id) => id !== groupId)
    } else {
      referralExpandedIds.value = [...referralExpandedIds.value, groupId]
    }
  }

  async function updateReferralGroup(item, event) {
    const select = event.target
    const next = select.value ? Number(select.value) : null
    const prev = item.group_id ?? null
    try {
      await api('/api/admin/referrals/' + item.id + '/group', {
        method: 'PUT',
        body: JSON.stringify({ group_id: next }),
      })
      await loadReferrals()
    } catch (error) {
      alert(error.message)
      select.value = prev ? String(prev) : ''
    }
  }

  async function deleteReferral(item) {
    if (!confirm('Удалить токен ' + item.token + '?')) return
    try {
      await api('/api/admin/referrals/' + item.id, { method: 'DELETE' })
      await loadReferrals()
    } catch (error) {
      alert(error.message)
    }
  }

  async function deleteReferralGroup(group) {
    if (!confirm('Удалить группу ' + group.name + '? Токены останутся без группы.')) return
    try {
      await api('/api/admin/referral-groups/' + group.id, { method: 'DELETE' })
      referralExpandedIds.value = referralExpandedIds.value.filter((id) => id !== group.id)
      await loadReferrals()
    } catch (error) {
      alert(error.message)
    }
  }

  async function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text)
      return
    }
    const area = document.createElement('textarea')
    area.value = text
    area.style.position = 'fixed'
    area.style.left = '-9999px'
    document.body.append(area)
    area.select()
    if (!document.execCommand('copy')) throw new Error('copy failed')
    area.remove()
  }

  async function copyReferralUrl(item, channel = 'tg') {
    const url = channel === 'site'
      ? referralSiteUrl(item.token)
      : referralTelegramUrl(item.token)
    if (!url) return
    const key = `${item.id}:${channel}`
    try {
      await copyText(url)
      copiedReferralIds.value = { ...copiedReferralIds.value, [key]: true }
      setTimeout(() => {
        const next = { ...copiedReferralIds.value }
        delete next[key]
        copiedReferralIds.value = next
      }, 1200)
    } catch {
      alert('Не удалось скопировать')
    }
  }

  async function copyUserKey(user) {
    if (!user?.id || userKeyCopyBusy.value[user.id]) return
    userKeyCopyBusy.value = { ...userKeyCopyBusy.value, [user.id]: true }
    try {
      const data = await api('/api/admin/users/' + user.id + '/key')
      const secret = String(data.secret || '').trim()
      if (!secret) throw new Error('no-key')
      await copyText(secret)
      copiedUserKeys.value = { ...copiedUserKeys.value, [user.id]: true }
      setTimeout(() => {
        const next = { ...copiedUserKeys.value }
        delete next[user.id]
        copiedUserKeys.value = next
      }, 1200)
    } catch (error) {
      alert(error.message === 'no-key' ? 'Ключ не найден' : (error.message || 'Не удалось скопировать'))
    } finally {
      const next = { ...userKeyCopyBusy.value }
      delete next[user.id]
      userKeyCopyBusy.value = next
    }
  }

  function modelRequests(row) {
    return String(row.requests) + ' · ' + row.tokens
  }

  function payerAmount(row) {
    return rub(row.rub) + ' · ' + usd(row.usd)
  }

  function topupAmount(item) {
    const bonus = Number(item.bonus_usd || 0)
    const base = rub(item.amount_rub) + ' · ' + usd(item.amount_usd)
    return bonus > 0 ? `${base} (+${usd(bonus)} бонус)` : base
  }

  async function settleTopup(item) {
    if (!item?.id || topupSettleBusy.value[item.id]) return
    topupSettleError.value = ''
    topupSettleBusy.value = { ...topupSettleBusy.value, [item.id]: true }
    try {
      const result = await api(`/api/admin/topups/${item.id}/settle`, { method: 'POST' })
      if (result.result === 'awaiting_supplier' || result.status === 'awaiting_supplier') {
        topupSettleError.value = 'Баланса поставщика всё ещё не хватает — пополните router.cheap и попробуйте снова.'
      }
      const topupsData = await api('/api/admin/topups')
      topups.value = topupsData.items
      awaitingSupplierCount.value = Number(topupsData.awaiting_supplier_count || 0)
    } catch (err) {
      topupSettleError.value = err?.message || 'Не удалось зачислить платёж'
    } finally {
      const next = { ...topupSettleBusy.value }
      delete next[item.id]
      topupSettleBusy.value = next
    }
  }

  onMounted(() => {
    if (authPhase.value !== 'checking') return
    load().catch(() => {
      bootError.value = 'Сессия истекла или сервер недоступен. Войдите снова.'
      showLogin()
    })
  })

  return {
    proxy,
    authPhase,
    isLoggedIn,
    password,
    loginError,
    bootError,
    loggingIn,
    activeTab,
    period,
    tabs,
    periodOptions,
    settingsForm,
    bonusTiers,
    mailEnabled,
    mailMissing,
    addBonusTier,
    removeBonusTier,
    rootKey,
    rootHint,
    supplierDisplay,
    supplierApiDisplay,
    supplierRealDisplay,
    ensureWalletChargeBusy,
    ensureWalletChargeStatus,
    ensureWalletChargeIsError,
    ensureWalletChargeOnKeys,
    syncKeysBusy,
    syncKeysStatus,
    syncKeysIsError,
    syncUpstreamKeys,
    saveStatus,
    saveStatusIsError,
    kpiGroups,
    revenueChart,
    spendChart,
    usersChart,
    models,
    spenders,
    payers,
    paymentStatuses,
    recentRequests,
    ledgerCheckCards,
    ledgerItems,
    filteredLedgerItems,
    ledgerSearch,
    ledgerKindFilter,
    ledgerUserFilter,
    ledgerLoading,
    loadLedger,
    onLedgerSearchInput,
    setLedgerKindFilter,
    setLedgerUserFilter,
    openUserLedger,
    ledgerForm,
    ledgerError,
    ledgerUserOptions,
    ledgerKindOptions,
    ledgerModalOpen,
    openLedgerModal,
    closeLedgerModal,
    financeSummary,
    financeSection,
    financeError,
    financeSaving,
    financeModal,
    financeExpenseForm,
    financeWithdrawalForm,
    financeAccountForm,
    financeDepositForm,
    financeTransferForm,
    financeCategoryForm,
    financeEditExpense,
    financeAccounts,
    financeExpenseCategories,
    financeWithdrawalCategories,
    financeExpenses,
    financeWithdrawals,
    financeOperations,
    financeProviders,
    creditModal,
    openFinanceModal,
    closeFinanceModal,
    financeDateOnly,
    loadFinance,
    addFinanceExpense,
    saveFinanceExpenseEdit,
    startEditExpense,
    addFinanceWithdrawal,
    deleteFinanceOperation,
    addFinanceAccount,
    setDefaultFinanceAccount,
    deleteFinanceAccount,
    addFinanceDeposit,
    addFinanceTransfer,
    addFinanceCategory,
    saveFinanceCategory,
    archiveFinanceCategory,
    financeKindClass,
    openCreditModal,
    closeCreditModal,
    submitCreditModal,
    topups,
    awaitingSupplierCount,
    topupSettleBusy,
    topupSettleError,
    settleTopup,
    topupStatusLabel,
    users,
    filteredUsers,
    usersSearch,
    userCredits,
    userCreditBusy,
    userCreditError,
    userDetailId,
    userDetail,
    userDetailLoading,
    userDetailError,
    userDetailPeriod,
    userDetailSpendChart,
    userDetailActiveKey,
    userLedgerSearch,
    userLedgerKind,
    filteredUserLedger,
    openUserDetail,
    closeUserDetail,
    setUserDetailPeriod,
    supportThreads,
    supportWaiting,
    supportFilterWaiting,
    supportActiveId,
    supportUser,
    supportMessages,
    supportDraft,
    supportError,
    supportSending,
    supportFiles,
    addSupportFiles,
    removeSupportFile,
    supportFileHeaders,
    supportLoading,
    loadSupportThreads,
    openSupportThread,
    sendSupportReply,
    supportPerson,
    supportPreview,
    emails,
    emailsFailedCount,
    emailsFilter,
    emailsLoading,
    emailsError,
    emailRetryBusy,
    loadEmails,
    setEmailsFilter,
    retryEmail,
    emailStatusLabel,
    emailStatusClass,
    referralGroups,
    referralRows,
    referralShowUserTokens,
    referralUserItems,
    referralModalOpen,
    referralToken,
    referralGroupId,
    referralError,
    groupName,
    groupError,
    copiedReferralIds,
    copiedUserKeys,
    userKeyCopyBusy,
    copyUserKey,
    login,
    logout,
    setTab,
    setPeriod,
    saveSettings,
    addLedgerEntry,
    deleteLedgerEntry,
    unblockUser,
    blockUser,
    deleteUser,
    openReferralModal,
    closeReferralModal,
    createReferralGroup,
    createReferral,
    toggleReferralGroup,
    updateReferralGroup,
    deleteReferral,
    deleteReferralGroup,
    copyReferralUrl,
    referralTelegramUrl,
    referralSiteUrl,
    referralTopupText,
    ledgerKindLabel,
    ledgerKindClass,
    ledgerAmountClass,
    ledgerAmountUsd,
    ledgerAmountRub,
    ledgerAmountText,
    ledgerNoteText,
    formatRecentAt,
    balances,
    balancesLoading,
    balancesSyncing,
    balancesError,
    balancesFilter,
    balancesSearch,
    balancesLoadedAt,
    balanceCards,
    filteredBalanceItems,
    loadBalances,
    openBalanceUser,
    modelRequests,
    payerAmount,
    topupAmount,
    person,
    rub,
    usd,
    usd4,
    usdApiReal,
    shortDate,
    conversion,
    statusBadgeClass,
  }
}
