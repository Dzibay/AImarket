import { computed, reactive, ref } from 'vue'

const POLL_MS = 2000

const DEPLOY_STATUS = {
  idle: 'Не запускалось',
  running: 'Идёт развёртывание…',
  ok: 'Готово',
  error: 'Ошибка',
}

function formatTime(iso) {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

// Вкладка «Прокси»: свой сервер с доменом сервиса вместо router.cheap для клиентов.
export function useAdminProxy(api, copyText) {
  const state = ref(null)
  const loading = ref(false)
  const busy = ref('')
  const error = ref('')
  const notice = ref('')
  const copied = ref('')
  const password = ref('')
  const form = reactive({ domain: '', ssh_host: '', ssh_port: 22, ssh_user: 'root' })
  let pollTimer = null

  const deploy = computed(() => state.value?.deploy || { status: 'idle', log: [] })
  const deployRunning = computed(() => deploy.value.status === 'running')
  const deployLabel = computed(() => DEPLOY_STATUS[deploy.value.status] || deploy.value.status)
  const check = computed(() => state.value?.check || null)
  const checkFresh = computed(
    () => Boolean(check.value) && check.value.domain === (state.value?.domain || ''),
  )
  const dirty = computed(() => {
    const s = state.value
    if (!s) return false
    return (
      form.domain.trim().toLowerCase() !== (s.domain || '') ||
      form.ssh_host.trim() !== (s.ssh_host || '') ||
      Number(form.ssh_port) !== Number(s.ssh_port || 22) ||
      form.ssh_user.trim() !== (s.ssh_user || 'root')
    )
  })
  const authorizedKeysCommand = computed(() => {
    const key = state.value?.ssh_public_key
    if (!key) return ''
    return (
      'mkdir -p ~/.ssh && chmod 700 ~/.ssh && ' +
      `echo '${key}' >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys`
    )
  })

  function apply(data, { syncForm = false } = {}) {
    state.value = data
    if (syncForm) {
      form.domain = data.domain || ''
      form.ssh_host = data.ssh_host || ''
      form.ssh_port = Number(data.ssh_port || 22)
      form.ssh_user = data.ssh_user || 'root'
    }
    schedulePoll()
  }

  function schedulePoll() {
    clearTimeout(pollTimer)
    pollTimer = null
    if (state.value?.deploy?.status === 'running') {
      pollTimer = setTimeout(poll, POLL_MS)
    }
  }

  async function poll() {
    pollTimer = null
    try {
      const data = await api('/api/admin/proxy')
      const finished = data.deploy?.status !== 'running'
      apply(data)
      if (finished) notice.value = data.deploy?.status === 'ok' ? 'Развёртывание завершено.' : ''
    } catch {
      pollTimer = setTimeout(poll, POLL_MS * 2)
    }
  }

  function stop() {
    clearTimeout(pollTimer)
    pollTimer = null
  }

  async function load() {
    loading.value = true
    error.value = ''
    try {
      apply(await api('/api/admin/proxy'), { syncForm: !dirty.value })
    } catch (err) {
      error.value = err?.message || 'Не удалось загрузить настройки прокси'
    } finally {
      loading.value = false
    }
  }

  async function run(kind, path, body, okMessage = '') {
    busy.value = kind
    error.value = ''
    notice.value = ''
    try {
      const data = await api(path, {
        method: kind === 'save' ? 'PUT' : 'POST',
        body: body === undefined ? undefined : JSON.stringify(body),
      })
      apply(data, { syncForm: kind === 'save' })
      if (okMessage) notice.value = okMessage
      return data
    } catch (err) {
      error.value = err?.message || 'Ошибка'
      return null
    } finally {
      busy.value = ''
    }
  }

  function save() {
    return run(
      'save',
      '/api/admin/proxy',
      {
        domain: form.domain.trim(),
        ssh_host: form.ssh_host.trim(),
        ssh_port: Number(form.ssh_port) || 22,
        ssh_user: form.ssh_user.trim() || 'root',
      },
      'Сохранено.',
    )
  }

  function generateKey() {
    if (
      state.value?.ssh_public_key &&
      !window.confirm('Создать новый ключ? Старый перестанет подходить, его придётся прописать на сервере заново.')
    ) {
      return null
    }
    return run('key', '/api/admin/proxy/ssh-key', undefined, 'SSH-ключ создан.')
  }

  async function startDeploy() {
    const data = await run('deploy', '/api/admin/proxy/deploy', { password: password.value })
    password.value = ''
    return data
  }

  function runCheck() {
    return run('check', '/api/admin/proxy/check')
  }

  function setEnabled(enabled) {
    if (
      enabled &&
      !window.confirm('Новым клиентам и в инструкциях будет показываться адрес прокси. Включить?')
    ) {
      return null
    }
    return run(
      'enable',
      '/api/admin/proxy/enable',
      { enabled },
      enabled ? 'Прокси включён: клиенты получают адрес прокси.' : 'Прокси выключен: клиенты получают router.cheap.',
    )
  }

  async function copy(id, text) {
    if (!text) return
    try {
      await copyText(text)
      copied.value = id
      setTimeout(() => {
        if (copied.value === id) copied.value = ''
      }, 1500)
    } catch {
      error.value = 'Не удалось скопировать'
    }
  }

  return reactive({
    state,
    loading,
    busy,
    error,
    notice,
    copied,
    password,
    form,
    deploy,
    deployRunning,
    deployLabel,
    check,
    checkFresh,
    dirty,
    authorizedKeysCommand,
    formatTime,
    load,
    stop,
    save,
    generateKey,
    startDeploy,
    runCheck,
    setEnabled,
    copy,
  })
}
