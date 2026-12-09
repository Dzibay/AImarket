<template>
  <div class="admin-page">
    <main>
      <div class="site-head">
        <h1>Aimarket</h1>
        <div class="links">
          <RouterLink to="/privacy">Политика</RouterLink>
          <RouterLink to="/cookies">Cookies</RouterLink>
          <RouterLink to="/consent">Согласие</RouterLink>
          <RouterLink to="/offer">Оферта</RouterLink>
          <button v-if="isLoggedIn" type="button" class="quiet sm logout" @click="logout">Выйти</button>
        </div>
      </div>

      <section v-if="authPhase === 'checking'" class="panel login-panel boot">
        <h2>Загрузка…</h2>
        <p class="muted">Проверяем сессию и подтягиваем данные.</p>
      </section>

      <section v-else-if="authPhase === 'guest'" class="panel login-panel">
        <h2>Вход</h2>
        <p v-if="bootError" class="error">{{ bootError }}</p>
        <label for="password">Пароль</label>
        <input
          id="password"
          v-model="password"
          type="password"
          autocomplete="current-password"
          :disabled="loggingIn"
          @keydown.enter="login"
        >
        <div class="row">
          <button type="button" :disabled="loggingIn || !password" @click="login">
            {{ loggingIn ? 'Входим…' : 'Войти' }}
          </button>
          <span v-if="loginError" class="error">{{ loginError }}</span>
        </div>
      </section>

      <div v-else>
        <nav class="tabs">
          <button
            v-for="tab in tabs"
            :key="tab.id"
            type="button"
            :class="{ on: activeTab === tab.id }"
            @click="setTab(tab.id)"
          >
            {{ tab.label }}
          </button>
        </nav>

        <section v-show="activeTab === 'analytics'" class="panel">
          <div class="panel-head">
            <h2>Аналитика</h2>
            <div class="periods">
              <button
                v-for="opt in periodOptions"
                :key="opt.days"
                type="button"
                :class="{ on: period === opt.days }"
                @click="setPeriod(opt.days)"
              >
                {{ opt.label }}
              </button>
            </div>
          </div>

          <div v-for="group in kpiGroups" :key="group.title" class="kpi-group">
            <h3 class="kpi-title">{{ group.title }}</h3>
            <div class="cards">
              <div v-for="card in group.cards" :key="card.label" class="card">
                <span>{{ card.label }}</span>
                <b>{{ card.value }}</b>
              </div>
            </div>
          </div>

          <div class="charts">
            <AdminChart
              title="Приток пользователей"
              tone="users"
              :subtitle="usersChart.subtitle"
              :total-label="usersChart.totalLabel"
              :bars="usersChart.bars"
              :ticks="usersChart.ticks"
            />
            <AdminChart
              title="Выручка по дням"
              tone="revenue"
              :subtitle="revenueChart.subtitle"
              :total-label="revenueChart.totalLabel"
              :bars="revenueChart.bars"
              :ticks="revenueChart.ticks"
            />
            <AdminChart
              title="Расход клиентов"
              tone="spend"
              :subtitle="spendChart.subtitle"
              :total-label="spendChart.totalLabel"
              :bars="spendChart.bars"
              :ticks="spendChart.ticks"
            />
          </div>

          <div class="split block">
            <div>
              <h3>Модели</h3>
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Модель</th>
                      <th class="num">Расход</th>
                      <th class="num">Запросы</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-if="!models.length" class="empty">
                      <td colspan="3">Пока пусто</td>
                    </tr>
                    <tr v-for="row in models" :key="row.model">
                      <td>{{ row.model }}</td>
                      <td class="num">{{ usdApiReal(row.usd, row.real_usd) }}</td>
                      <td class="num">{{ modelRequests(row) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div>
              <h3>Кто сколько потратил</h3>
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Клиент</th>
                      <th class="num">Расход</th>
                      <th class="num">Запросы</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-if="!spenders.length" class="empty">
                      <td colspan="3">Пока пусто</td>
                    </tr>
                    <tr v-for="row in spenders" :key="row.name + row.usd">
                      <td>{{ row.name }}</td>
                      <td class="num">{{ usdApiReal(row.usd, row.real_usd) }}</td>
                      <td class="num">{{ row.requests }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
          <div class="split block">
            <div>
              <h3>Кто сколько оплатил</h3>
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Клиент</th>
                      <th class="num">Оплата</th>
                      <th class="num">Платежи</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-if="!payers.length" class="empty">
                      <td colspan="3">Пока пусто</td>
                    </tr>
                    <tr v-for="row in payers" :key="row.name + row.rub">
                      <td>{{ row.name }}</td>
                      <td class="num">{{ payerAmount(row) }}</td>
                      <td class="num">{{ row.payments }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div>
              <h3>Статусы платежей</h3>
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Статус</th>
                      <th class="num">Штук</th>
                      <th class="num">Сумма</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-if="!paymentStatuses.length" class="empty">
                      <td colspan="3">Пока пусто</td>
                    </tr>
                    <tr v-for="row in paymentStatuses" :key="row.status">
                      <td>
                        <span class="badge" :class="statusBadgeClass(row.status)">{{ row.status }}</span>
                      </td>
                      <td class="num">{{ row.count }}</td>
                      <td class="num">{{ rub(row.rub) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </div>
          <div class="block">
            <h3>Последние запросы</h3>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Когда</th>
                    <th>Клиент</th>
                    <th>Модель</th>
                    <th class="num">Токены</th>
                    <th class="num">Расход</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="!recentRequests.length" class="empty">
                    <td colspan="5">Пока пусто</td>
                  </tr>
                  <tr v-for="(row, index) in recentRequests" :key="index">
                    <td>{{ formatRecentAt(row.at) }}</td>
                    <td>{{ row.name }}</td>
                    <td>{{ row.model }}</td>
                    <td class="num">{{ row.tokens }}</td>
                    <td class="num">{{ usdApiReal(row.usd, row.real_usd) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section v-show="activeTab === 'settings'" class="panel">
          <div class="panel-head">
            <h2>Настройки</h2>
            <div class="stat-line">Поставщик: <strong>{{ supplierDisplay }}</strong></div>
          </div>
          <div class="settings-grid">
            <div class="settings-block wide">
              <h3>Router.cheap</h3>
              <label for="root">Корневой API-ключ</label>
              <input
                id="root"
                v-model="rootKey"
                type="password"
                placeholder="Не менять — оставить пустым"
                autocomplete="off"
              >
              <p class="muted">{{ rootHint }}</p>
              <p class="muted small">
                Баланс квоты: <b>{{ supplierRealDisplay }}</b> real
                · <b>{{ supplierApiDisplay }}</b> API
                <template v-if="Number(settingsForm.supplier_api_usd_rate || 1) !== 1">
                  (×{{ settingsForm.supplier_api_usd_rate }})
                </template>
              </p>
              <p class="muted small">
                Новые ключи создаются с «считать лимит по списанию с баланса».
                Старые подхватываются при сверке; можно обновить все сразу.
              </p>
              <div class="row">
                <button
                  type="button"
                  class="quiet sm"
                  :disabled="ensureWalletChargeBusy"
                  @click="ensureWalletChargeOnKeys"
                >
                  {{ ensureWalletChargeBusy ? 'Обновляю ключи…' : 'Включить лимит по списанию на всех ключах' }}
                </button>
                <button
                  type="button"
                  class="quiet sm"
                  :disabled="syncKeysBusy"
                  @click="syncUpstreamKeys"
                >
                  {{ syncKeysBusy ? 'Сверяю…' : 'Сверить балансы с ключами' }}
                </button>
                <span
                  v-if="ensureWalletChargeStatus"
                  :class="ensureWalletChargeIsError ? 'error' : 'ok-text'"
                >{{ ensureWalletChargeStatus }}</span>
                <span
                  v-if="syncKeysStatus"
                  :class="syncKeysIsError ? 'error' : 'ok-text'"
                >{{ syncKeysStatus }}</span>
              </div>
            </div>
            <div class="settings-block">
              <h3>Сайт</h3>
              <label for="base">Публичный адрес</label>
              <input id="base" v-model="settingsForm.public_base_url" placeholder="https://example.com">
            </div>
            <div class="settings-block">
              <h3>Цена</h3>
              <label for="price">Курс для клиентов, ₽/$</label>
              <input id="price" v-model="settingsForm.usd_price_rub" inputmode="decimal" placeholder="100">
              <label for="supplier-price">Курс поставщика, ₽/$</label>
              <input
                id="supplier-price"
                v-model="settingsForm.supplier_usd_price_rub"
                inputmode="decimal"
                placeholder="как у клиентов"
              >
              <p class="muted small">Если пусто — для финансов берётся клиентский курс.</p>
              <label for="supplier-api-rate">API-$ за $1 в кабинете поставщика</label>
              <input
                id="supplier-api-rate"
                v-model="settingsForm.supplier_api_usd_rate"
                inputmode="decimal"
                placeholder="1"
              >
              <p class="muted small">
                API-$ = реальные $ кабинета × курс. Клиенты видят баланс в API-$, а лимит ключа
                у router.cheap выставляется в реальных $ (баланс ÷ курс). При смене курса все ключи
                пересчитываются в фоне так, чтобы балансы клиентов в API-$ не изменились.
              </p>
              <label for="min-topup">Минимальное пополнение, $</label>
              <input id="min-topup" v-model="settingsForm.min_topup_usd" inputmode="decimal" placeholder="10">
            </div>
            <div class="settings-block wide">
              <h3>Бонусы к пополнению</h3>
              <p class="muted">
                Применяется самый высокий подходящий порог. Бонус зачисляется сверх оплаченной суммы
                и показывается на сайте и в боте до оплаты.
              </p>
              <div v-for="(tier, index) in bonusTiers" :key="index" class="bonus-row">
                <label>От, $</label>
                <input v-model="tier.min_usd" inputmode="decimal" placeholder="100">
                <label>Бонус, %</label>
                <input v-model="tier.percent" inputmode="decimal" placeholder="10">
                <button type="button" class="danger sm" @click="removeBonusTier(index)">Убрать</button>
              </div>
              <button type="button" class="quiet sm" @click="addBonusTier">Добавить порог</button>
            </div>
            <div class="settings-block">
              <h3>Реферальная программа</h3>
              <label for="referral-bonus">Бонус рефереру, %</label>
              <input
                id="referral-bonus"
                v-model="settingsForm.referral_bonus_percent"
                inputmode="decimal"
                placeholder="20"
              >
              <p class="muted small">
                Процент от суммы покупки приглашённого (без бонуса к его пополнению).
                По умолчанию 20%: купил $100 + бонус $10 → рефереру $20.
                0 — начисления выключены, ссылки в кабинете остаются.
              </p>
            </div>
            <div class="settings-block">
              <h3>Почта</h3>
              <p class="muted">
                SMTP задаётся в <code>.env</code> в корне проекта, затем перезапустите backend:
                <code>docker compose up -d --build backend</code>.
                <span v-if="mailEnabled" class="badge ok">настроено</span>
                <span v-else class="badge warn">не настроено — письма не уходят</span>
              </p>
              <p v-if="!mailEnabled && mailMissing.length" class="muted small mail-hint">
                Не хватает: {{ mailMissing.join(', ') }}.
                Нужны как минимум <code>SMTP_HOST</code> и <code>SMTP_USER</code>
                (или <code>SMTP_FROM</code>, если совпадает с разрешённым отправителем).
              </p>
            </div>
            <div class="settings-block">
              <h3>Документы</h3>
              <label for="offer-date">Дата редакции</label>
              <input id="offer-date" v-model="settingsForm.offer_date" type="date">
              <label for="offer-email">Почта</label>
              <input id="offer-email" v-model="settingsForm.offer_email" type="email" placeholder="support@example.com">
            </div>
            <div class="settings-block">
              <h3>Поддержка</h3>
              <label for="support-username">Telegram (публичный контакт)</label>
              <input id="support-username" v-model="settingsForm.support_username" placeholder="support_username">
              <label for="support-chat-id">ID группы с темами (чат поддержки)</label>
              <input
                id="support-chat-id"
                v-model="settingsForm.support_telegram_chat_id"
                inputmode="numeric"
                placeholder="-1001234567890"
              >
              <p class="muted small">
                Супергруппа с включёнными Topics. Добавьте туда бота как админа.
                Сообщения с сайта создают темы; ответы в теме уходят пользователю на сайте.
              </p>
            </div>
          </div>
          <div class="row">
            <button type="button" @click="saveSettings">Сохранить</button>
            <span v-if="saveStatus" :class="saveStatusIsError ? 'error' : 'ok-text'">{{ saveStatus }}</span>
          </div>
        </section>

        <section v-show="activeTab === 'finance'" class="panel tab-finance">
          <div class="panel-head finance-head">
            <div>
              <h2>Финансы</h2>
              <p class="muted finance-sub">Счета, расходы, выводы и доступная сумма</p>
            </div>
            <button type="button" class="quiet sm" :disabled="financeSaving" @click="loadFinance">Обновить</button>
          </div>

          <div
            v-if="financeSummary?.supplier_needs_topup"
            class="finance-alert"
          >
            Нужно пополнить баланс поставщика на
            <b>{{ usd(financeSummary.supplier_shortfall_usd) }}</b> API
            <span class="muted">
              (≈ {{ rub(financeSummary.supplier_shortfall_rub) }} по курсу поставщика
              {{ Number(financeSummary.supplier_rate || 0).toFixed(2) }} ₽/$).
              Обязательства к возврату {{ usd(financeSummary.refund_liability_usd) }},
              балансы клиентов {{ usd(financeSummary.customer_liability_usd) }},
              у поставщика {{ usd(financeSummary.supplier_balance_usd) }} API
              / {{ usd(financeSummary.supplier_balance_real_usd) }} real.
            </span>
          </div>

          <div v-if="financeSummary" class="finance-kpis">
            <div class="finance-kpi emphasis" :class="financeSummary.available_rub >= 0 ? 'ok' : 'bad'">
              <span>Доступно к выводу</span>
              <b>{{ rub(financeSummary.available_rub) }}</b>
              <small>касса − обязательства к возврату</small>
            </div>
            <div class="finance-kpi">
              <span>Касса по счетам</span>
              <b>{{ rub(financeSummary.cash_rub) }}</b>
            </div>
            <div class="finance-kpi">
              <span>Обязательства к возврату</span>
              <b>{{ usd(financeSummary.refund_liability_usd) }}</b>
              <small>{{ rub(financeSummary.refund_liability_rub) }} · 14 дней с оплаты</small>
            </div>
            <div class="finance-kpi">
              <span>Вне окна возврата</span>
              <b>{{ usd(financeSummary.settled_payment_usd) }}</b>
              <small>{{ rub(financeSummary.settled_payment_rub) }} · оплаченная часть</small>
            </div>
            <div class="finance-kpi">
              <span>Бонусы на балансах</span>
              <b>{{ usd(financeSummary.bonus_remaining_usd) }}</b>
              <small>{{ rub(financeSummary.bonus_remaining_rub) }} · выдано {{ usd(financeSummary.bonus_granted_usd) }}</small>
            </div>
            <div class="finance-kpi">
              <span>Разморожено у поставщика</span>
              <b>{{ usd(financeSummary.supplier_reclaimed_usd) }}</b>
              <small>
                {{ rub(financeSummary.supplier_reclaimed_rub) }}
                · ключей {{ financeSummary.supplier_reclaimed_keys || 0 }}
              </small>
            </div>
            <div class="finance-kpi">
              <span>Балансы клиентов</span>
              <b>{{ usd(financeSummary.customer_liability_usd) }}</b>
              <small>{{ rub(financeSummary.customer_liability_rub) }} · все остатки</small>
            </div>
            <div class="finance-kpi" :class="{ bad: financeSummary.supplier_needs_topup }">
              <span>Поставщик</span>
              <b>{{ usd(financeSummary.supplier_balance_usd) }} API</b>
              <small>
                {{ usd(financeSummary.supplier_balance_real_usd) }} real
                · ×{{ Number(financeSummary.supplier_api_usd_rate || 1) }}
                · {{ Number(financeSummary.supplier_rate || 0).toFixed(2) }} ₽/$
              </small>
            </div>
            <div class="finance-kpi">
              <span>Расходы</span>
              <b>{{ rub(financeSummary.expenses_total_rub) }}</b>
            </div>
            <div class="finance-kpi">
              <span>Выводы</span>
              <b>{{ rub(financeSummary.withdrawals_total_rub) }}</b>
            </div>
          </div>

          <div class="finance-filters">
            <button type="button" class="quiet sm" :class="{ on: financeSection === 'expenses' }" @click="financeSection = 'expenses'">Расходы</button>
            <button type="button" class="quiet sm" :class="{ on: financeSection === 'withdrawals' }" @click="financeSection = 'withdrawals'">Выводы</button>
            <button type="button" class="quiet sm" :class="{ on: financeSection === 'accounts' }" @click="financeSection = 'accounts'">Счета</button>
            <button type="button" class="quiet sm" :class="{ on: financeSection === 'categories' }" @click="financeSection = 'categories'">Категории</button>
            <button type="button" class="quiet sm" :class="{ on: financeSection === 'operations' }" @click="financeSection = 'operations'">Операции</button>
          </div>
          <p v-if="financeError" class="error">{{ financeError }}</p>

          <div v-show="financeSection === 'expenses'" class="finance-card wide">
            <div class="finance-card-head">
              <h3>Расходы</h3>
              <button type="button" class="sm" :disabled="financeSaving" @click="openFinanceModal('expense')">
                <AppIcon name="plus" :size="14" />
                Добавить
              </button>
            </div>
            <div class="table-wrap">
              <table class="finance-table finance-ops-table">
                <thead>
                  <tr>
                    <th>Дата</th>
                    <th>Счёт</th>
                    <th>Категория</th>
                    <th>Комментарий</th>
                    <th class="num">Сумма</th>
                    <th class="actions"></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="!financeExpenses.length" class="empty"><td colspan="6">Пока нет расходов</td></tr>
                  <tr v-for="item in financeExpenses" :key="item.id">
                    <td class="nowrap muted">{{ financeDateOnly(item.occurred_at) }}</td>
                    <td>{{ item.account_name }}</td>
                    <td>
                      <span
                        v-if="item.category_name"
                        class="cat-chip"
                        :style="{ background: item.category_color || '#eee' }"
                      >{{ item.category_name }}</span>
                      <span v-else class="muted">—</span>
                    </td>
                    <td class="finance-note-cell">{{ item.note || '—' }}</td>
                    <td class="num">{{ rub(item.amount_rub) }}</td>
                    <td class="actions">
                      <div class="actions-inner">
                        <button type="button" class="quiet sm" @click="startEditExpense(item)">Изм.</button>
                        <button type="button" class="icon-btn danger-ghost" title="Удалить" @click="deleteFinanceOperation(item.id, 'расход')">
                          <AppIcon name="trash" :size="15" />
                        </button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div v-show="financeSection === 'withdrawals'" class="finance-card wide">
            <div class="finance-card-head">
              <h3>Выводы</h3>
              <button type="button" class="sm" :disabled="financeSaving" @click="openFinanceModal('withdrawal')">
                <AppIcon name="plus" :size="14" />
                Добавить
              </button>
            </div>
            <div class="table-wrap">
              <table class="finance-table finance-ops-table">
                <thead>
                  <tr><th>Дата</th><th>Счёт</th><th>Категория</th><th>Комментарий</th><th class="num">Сумма</th><th class="actions"></th></tr>
                </thead>
                <tbody>
                  <tr v-if="!financeWithdrawals.length" class="empty"><td colspan="6">Пока нет выводов</td></tr>
                  <tr v-for="item in financeWithdrawals" :key="item.id">
                    <td class="nowrap muted">{{ financeDateOnly(item.occurred_at) }}</td>
                    <td>{{ item.account_name }}</td>
                    <td>
                      <span v-if="item.category_name" class="cat-chip" :style="{ background: item.category_color || '#eee' }">{{ item.category_name }}</span>
                      <span v-else class="muted">—</span>
                    </td>
                    <td class="finance-note-cell">{{ item.note || '—' }}</td>
                    <td class="num">{{ rub(item.amount_rub) }}</td>
                    <td class="actions">
                      <div class="actions-inner">
                        <button type="button" class="icon-btn danger-ghost" @click="deleteFinanceOperation(item.id, 'вывод')">
                          <AppIcon name="trash" :size="15" />
                        </button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div v-show="financeSection === 'accounts'" class="finance-card wide">
            <div class="finance-card-head">
              <h3>Счета</h3>
              <div class="finance-card-actions">
                <button type="button" class="quiet sm" :disabled="financeSaving || !financeAccounts.length" @click="openFinanceModal('deposit')">Пополнить</button>
                <button type="button" class="quiet sm" :disabled="financeSaving || financeAccounts.length < 2" @click="openFinanceModal('transfer')">Перевод</button>
                <button type="button" class="sm" :disabled="financeSaving" @click="openFinanceModal('account')">
                  <AppIcon name="plus" :size="14" />
                  Счёт
                </button>
              </div>
            </div>
            <p class="muted small">Для счёта ЮKassa при создании подтянутся все прошлые оплаты.</p>
            <div class="table-wrap" style="margin-top:12px">
              <table class="finance-table finance-accounts-table">
                <thead>
                  <tr>
                    <th>Счёт</th>
                    <th>Провайдер</th>
                    <th class="num">Баланс</th>
                    <th class="actions"></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="!financeAccounts.length" class="empty"><td colspan="4">Создайте хотя бы один счёт</td></tr>
                  <tr v-for="a in financeAccounts" :key="a.id">
                    <td>
                      <div class="account-name">
                        <b>{{ a.name }}</b>
                        <span v-if="a.is_default" class="badge ok">дефолт</span>
                      </div>
                    </td>
                    <td>{{ a.provider_label || '—' }}</td>
                    <td class="num">{{ rub(a.balance_rub) }}</td>
                    <td class="actions">
                      <div class="actions-inner">
                        <button
                          v-if="!a.is_default"
                          type="button"
                          class="quiet sm"
                          @click="setDefaultFinanceAccount(a)"
                        >Дефолт</button>
                        <button type="button" class="icon-btn danger-ghost" title="Удалить" @click="deleteFinanceAccount(a)">
                          <AppIcon name="trash" :size="15" />
                        </button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div v-show="financeSection === 'categories'" class="finance-card wide">
            <div class="finance-card-head">
              <h3>Категории</h3>
              <button type="button" class="sm" :disabled="financeSaving" @click="openFinanceModal('category')">
                <AppIcon name="plus" :size="14" />
                Добавить
              </button>
            </div>
            <div class="table-wrap">
              <table class="finance-table finance-cats-table">
                <thead>
                  <tr><th>Тип</th><th>Название</th><th>Цвет</th><th class="actions"></th></tr>
                </thead>
                <tbody>
                  <tr v-for="c in (financeSummary?.categories || [])" :key="c.id">
                    <td class="nowrap">{{ c.kind === 'expense' ? 'Расход' : 'Вывод' }}</td>
                    <td>
                      <input
                        v-model="c.name"
                        class="cat-name-input"
                        @change="saveFinanceCategory(c)"
                      >
                    </td>
                    <td>
                      <input
                        v-model="c.color"
                        class="cat-color-input"
                        type="color"
                        @change="saveFinanceCategory(c)"
                      >
                    </td>
                    <td class="actions">
                      <div class="actions-inner">
                        <button type="button" class="icon-btn danger-ghost" title="Удалить" @click="archiveFinanceCategory(c)">
                          <AppIcon name="trash" :size="15" />
                        </button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div v-show="financeSection === 'operations'" class="finance-card wide">
            <h3>Все операции</h3>
            <div class="table-wrap">
              <table class="finance-table finance-ops-table ops-log">
                <thead>
                  <tr><th>Дата</th><th>Тип</th><th>Счёт</th><th>Категория / куда</th><th>Комментарий</th><th class="num">Сумма</th></tr>
                </thead>
                <tbody>
                  <tr v-if="!financeOperations.length" class="empty"><td colspan="6">Пока пусто</td></tr>
                  <tr v-for="item in financeOperations" :key="item.id">
                    <td class="nowrap muted">{{ financeDateOnly(item.occurred_at) }}</td>
                    <td><span class="kind-badge" :class="financeKindClass(item.kind)">{{ item.kind_label }}</span></td>
                    <td>{{ item.account_name }}</td>
                    <td>
                      <span v-if="item.kind === 'transfer'">→ {{ item.counterparty_name }}</span>
                      <span v-else-if="item.category_name" class="cat-chip" :style="{ background: item.category_color || '#eee' }">{{ item.category_name }}</span>
                      <span v-else class="muted">—</span>
                    </td>
                    <td class="finance-note-cell">{{ item.note || '—' }}</td>
                    <td class="num">{{ rub(item.amount_rub) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section v-show="activeTab === 'payments'" class="panel">
          <div class="panel-head"><h2>Платежи</h2></div>
          <p v-if="awaitingSupplierCount > 0" class="notice bad topup-supplier-alert">
            {{ awaitingSupplierCount }} {{ awaitingSupplierCount === 1 ? 'платёж оплачен' : 'платежа оплачены' }} в ЮKassa,
            но не зачислен — не хватает баланса на router.cheap. Пополните поставщика и нажмите «Зачислить».
          </p>
          <p v-if="topupSettleError" class="notice bad">{{ topupSettleError }}</p>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Когда</th>
                  <th>Клиент</th>
                  <th class="num">Сумма</th>
                  <th>Статус</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="!topups.length" class="empty">
                  <td colspan="5">Пока пусто</td>
                </tr>
                <tr v-for="item in topups" :key="item.id" :class="{ 'row-alert': item.status === 'awaiting_supplier' }">
                  <td class="nowrap">{{ formatRecentAt(item.created_at) }}</td>
                  <td>{{ person(item) }}</td>
                  <td class="num">{{ topupAmount(item) }}</td>
                  <td>
                    <span :class="['badge', statusBadgeClass(item.status)]">{{ topupStatusLabel(item.status) }}</span>
                  </td>
                  <td class="actions-cell">
                    <button
                      v-if="item.status === 'awaiting_supplier'"
                      type="button"
                      class="btn sm"
                      :disabled="topupSettleBusy[item.id]"
                      @click="settleTopup(item)"
                    >
                      {{ topupSettleBusy[item.id] ? 'Зачисляем…' : 'Зачислить' }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section v-show="activeTab === 'ledger'" class="panel tab-ledger">
          <div class="panel-head ledger-head">
            <div>
              <h2>Транзакции</h2>
              <p class="muted ledger-sub">История операций и сверка платежей</p>
            </div>
            <span class="stat-line">
              {{ ledgerLoading ? 'Загрузка…' : 'Показано' }}:
              <strong>{{ filteredLedgerItems.length }}</strong>
            </span>
          </div>

          <div class="ledger-checks">
            <div
              v-for="card in ledgerCheckCards"
              :key="card.label"
              class="ledger-check"
              :class="card.tone || (card.ok ? 'neutral' : 'bad')"
            >
              <span class="ledger-check-label">{{ card.label }}</span>
              <b class="ledger-check-value">{{ card.value }}</b>
              <small v-if="card.hint" class="ledger-check-hint">{{ card.hint }}</small>
            </div>
          </div>

          <div class="ledger-list">
            <div class="ledger-list-head">
              <h3>Список транзакций</h3>
              <div class="ledger-list-tools">
                <label class="ledger-search">
                  <AppIcon name="search" :size="15" />
                  <input
                    v-model="ledgerSearch"
                    type="search"
                    placeholder="Поиск по клиенту, id или заметке…"
                    @input="onLedgerSearchInput"
                  >
                </label>
                <label class="ledger-user-filter">
                  <select
                    :value="ledgerUserFilter"
                    aria-label="Клиент"
                    @change="setLedgerUserFilter($event.target.value)"
                  >
                    <option value="">Все клиенты</option>
                    <option
                      v-for="item in ledgerUserOptions"
                      :key="item.id"
                      :value="String(item.id)"
                    >
                      {{ person(item) }}
                    </option>
                  </select>
                </label>
                <button type="button" class="sm" @click="openLedgerModal">
                  <AppIcon name="plus" :size="14" />
                  Добавить
                </button>
              </div>
            </div>
            <div class="ledger-kind-filters" role="tablist" aria-label="Тип операции">
              <button
                type="button"
                role="tab"
                :class="{ on: !ledgerKindFilter }"
                :aria-selected="!ledgerKindFilter"
                @click="setLedgerKindFilter('')"
              >Все</button>
              <button
                v-for="opt in ledgerKindOptions"
                :key="opt.value"
                type="button"
                role="tab"
                :class="{ on: ledgerKindFilter === opt.value }"
                :aria-selected="ledgerKindFilter === opt.value"
                @click="setLedgerKindFilter(opt.value)"
              >{{ opt.label }}</button>
            </div>
            <div class="table-wrap ledger-table-wrap">
              <table class="ledger-table">
                <thead>
                  <tr>
                    <th>Дата</th>
                    <th>Клиент</th>
                    <th>Операция</th>
                    <th class="num">Сумма</th>
                    <th class="actions" aria-label="Действия"></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="!filteredLedgerItems.length" class="empty">
                    <td colspan="5">{{ ledgerItems.length || ledgerLoading ? 'Ничего не найдено' : 'Пока пусто' }}</td>
                  </tr>
                  <tr v-for="item in filteredLedgerItems" :key="item.id">
                    <td class="nowrap muted ledger-when">{{ financeDateOnly(item.created_at) }}</td>
                    <td>
                      <button type="button" class="user-cell compact linkish" @click="openUserDetail(item.user_id)">
                        <span
                          class="user-channel"
                          :class="item.telegram_id ? 'tg' : 'web'"
                          :title="item.telegram_id ? 'Telegram' : 'Сайт'"
                        >
                          <AppIcon :name="item.telegram_id ? 'telegram' : 'mail'" :size="13" />
                        </span>
                        <span class="user-name">{{ person(item) }}</span>
                      </button>
                    </td>
                    <td>
                      <div class="ledger-op">
                        <span class="kind-badge" :class="ledgerKindClass(item.kind)">
                          {{ ledgerKindLabel(item.kind) }}
                        </span>
                        <span v-if="ledgerNoteText(item)" class="ledger-note" :title="ledgerNoteText(item)">
                          {{ ledgerNoteText(item) }}
                        </span>
                      </div>
                    </td>
                    <td class="num">
                      <div class="ledger-amt" :class="ledgerAmountClass(item)">
                        <span class="ledger-usd">{{ ledgerAmountUsd(item) }}</span>
                        <span v-if="ledgerAmountRub(item)" class="ledger-rub">{{ ledgerAmountRub(item) }}</span>
                      </div>
                    </td>
                    <td class="actions">
                      <button
                        type="button"
                        class="icon-btn danger-ghost"
                        title="Удалить"
                        aria-label="Удалить"
                        @click="deleteLedgerEntry(item.id)"
                      >
                        <AppIcon name="trash" :size="15" />
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <section v-show="activeTab === 'emails'" class="panel tab-emails">
          <div class="panel-head">
            <h2>Письма</h2>
            <div class="users-toolbar">
              <div class="periods">
                <button
                  type="button"
                  :class="{ on: emailsFilter === 'all' }"
                  @click="setEmailsFilter('all')"
                >
                  Все
                </button>
                <button
                  type="button"
                  :class="{ on: emailsFilter === 'failed' }"
                  @click="setEmailsFilter('failed')"
                >
                  Ошибки
                  <span v-if="emailsFailedCount" class="badge bad">{{ emailsFailedCount }}</span>
                </button>
                <button
                  type="button"
                  :class="{ on: emailsFilter === 'sent' }"
                  @click="setEmailsFilter('sent')"
                >
                  Отправленные
                </button>
                <button
                  type="button"
                  :class="{ on: emailsFilter === 'pending' }"
                  @click="setEmailsFilter('pending')"
                >
                  В очереди
                </button>
              </div>
              <button type="button" class="quiet sm" :disabled="emailsLoading" @click="loadEmails">
                Обновить
              </button>
            </div>
          </div>
          <p class="muted users-sub">
            Журнал SMTP без тела письма. Повтор пересобирает письмо с новым токеном входа.
          </p>
          <p v-if="emailsError" class="error">{{ emailsError }}</p>
          <div class="table-wrap">
            <table class="emails-table">
              <thead>
                <tr>
                  <th>Когда</th>
                  <th>Кому</th>
                  <th>Тип</th>
                  <th>Тема</th>
                  <th>Статус</th>
                  <th class="num">Попытки</th>
                  <th>Ошибка</th>
                  <th class="actions" aria-label="Действия"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="emailsLoading && !emails.length" class="empty">
                  <td colspan="8">Загрузка…</td>
                </tr>
                <tr v-else-if="!emails.length" class="empty">
                  <td colspan="8">Пока пусто</td>
                </tr>
                <tr v-for="item in emails" :key="item.id">
                  <td class="nowrap muted">{{ formatRecentAt(item.created_at) }}</td>
                  <td>
                    <div class="email-to">
                      <strong>{{ item.to_email }}</strong>
                      <span v-if="item.user_id" class="muted small">
                        #{{ item.user_id }}
                        <template v-if="item.first_name || item.username">
                          · {{ person(item) }}
                        </template>
                      </span>
                    </div>
                  </td>
                  <td class="nowrap">{{ item.kind_label }}</td>
                  <td>{{ item.subject }}</td>
                  <td>
                    <span class="badge" :class="emailStatusClass(item.status)">
                      {{ emailStatusLabel(item.status) }}
                    </span>
                  </td>
                  <td class="num">{{ item.attempts }}</td>
                  <td class="email-error">
                    <span v-if="item.last_error" :title="item.last_error">{{ item.last_error }}</span>
                    <span v-else class="muted">—</span>
                  </td>
                  <td class="actions">
                    <button
                      v-if="item.can_retry"
                      type="button"
                      class="quiet sm"
                      :disabled="!!emailRetryBusy[item.id]"
                      @click="retryEmail(item)"
                    >
                      {{ emailRetryBusy[item.id] ? '…' : 'Повторить' }}
                    </button>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section v-show="activeTab === 'support'" class="panel">
          <div class="panel-head">
            <h2>Поддержка</h2>
            <label class="support-filter">
              <input
                v-model="supportFilterWaiting"
                type="checkbox"
                @change="loadSupportThreads"
              >
              Только ждут ответа
              <span v-if="supportWaiting" class="badge warn">{{ supportWaiting }}</span>
            </label>
          </div>
          <div class="support-layout">
            <div class="support-list">
              <button
                v-for="item in supportThreads"
                :key="item.thread_key"
                type="button"
                class="support-item"
                :class="{ on: supportActiveId === item.thread_key, waiting: item.waiting }"
                @click="openSupportThread(item.thread_key)"
              >
                <span class="support-item-top">
                  <b>{{ supportPerson(item) }}</b>
                  <span v-if="item.waiting" class="badge warn">{{ item.pending }}</span>
                </span>
                <span class="muted small">{{ supportPreview(item.last_body) }}</span>
                <span class="muted small">{{ formatRecentAt(item.last_at) }}</span>
              </button>
              <p v-if="!supportThreads.length" class="muted small empty-hint">Диалогов пока нет</p>
            </div>
            <div class="support-chat-pane">
              <template v-if="supportActiveId && supportUser">
                <div class="support-chat-head">
                  <div>
                    <strong>{{ supportPerson(supportUser) }}</strong>
                    <p class="muted small">
                      <template v-if="supportUser.kind === 'guest'">гость · </template>#{{ supportUser.id }}
                      <template v-if="supportUser.blocked"> · заблокирован</template>
                    </p>
                  </div>
                </div>
                <div class="admin-support-thread">
                  <p v-if="supportLoading && !supportMessages.length" class="muted small">Загрузка…</p>
                  <div
                    v-for="msg in supportMessages"
                    :key="msg.id"
                    class="support-bubble"
                    :class="msg.author === 'staff' ? 'staff' : 'user'"
                  >
                    <p v-if="msg.body">{{ msg.body }}</p>
                    <div v-if="msg.attachments?.length" class="support-shots">
                      <SupportShot
                        v-for="file in msg.attachments"
                        :key="file.id"
                        :src="`/api/admin/support/files/${file.id}`"
                        :headers="supportFileHeaders()"
                        :alt="file.name || 'Скриншот'"
                      />
                    </div>
                    <time>{{ formatRecentAt(msg.created_at) }}</time>
                  </div>
                </div>
                <form class="support-composer" @submit.prevent="sendSupportReply">
                  <textarea
                    v-model="supportDraft"
                    rows="3"
                    maxlength="4000"
                    placeholder="Ответ поддержки…"
                    :disabled="supportSending"
                    @keydown.enter.exact.prevent="sendSupportReply"
                    @paste="onSupportPaste"
                  />
                  <div v-if="supportFiles.length" class="support-pending">
                    <span v-for="item in supportFiles" :key="item.id" class="support-pending-item">
                      <img :src="item.url" alt="">
                      <button type="button" aria-label="Убрать фото" @click="removeSupportFile(item.id)">×</button>
                    </span>
                  </div>
                  <div class="row">
                    <label class="support-attach" :class="{ off: supportSending || supportFiles.length >= 4 }">
                      Фото
                      <input
                        type="file"
                        accept="image/jpeg,image/png,image/webp,image/gif"
                        multiple
                        :disabled="supportSending || supportFiles.length >= 4"
                        @change="onSupportPick"
                      >
                    </label>
                    <button type="submit" :disabled="supportSending || (!supportDraft.trim() && !supportFiles.length)">
                      {{ supportSending ? 'Отправка…' : 'Ответить' }}
                    </button>
                    <span v-if="supportError" class="error">{{ supportError }}</span>
                  </div>
                </form>
              </template>
              <p v-else class="muted support-placeholder">Выберите диалог слева</p>
            </div>
          </div>
        </section>

        <section v-show="activeTab === 'users'" class="panel tab-users">
          <template v-if="userDetailId">
            <div class="panel-head users-head user-detail-head">
              <div class="user-detail-nav">
                <button type="button" class="quiet sm user-back" @click="closeUserDetail">
                  <AppIcon name="arrow-left" :size="14" />
                  К списку
                </button>
                <div v-if="userDetail?.user" class="user-detail-title">
                  <span
                    class="user-channel lg"
                    :class="userDetail.user.channel === 'telegram' ? 'tg' : 'web'"
                  >
                    <AppIcon :name="userDetail.user.channel === 'telegram' ? 'telegram' : 'mail'" :size="16" />
                  </span>
                  <div>
                    <h2>{{ person(userDetail.user) }}</h2>
                    <p class="muted users-sub">
                      #{{ userDetail.user.id }}
                      <template v-if="userDetail.user.email"> · {{ userDetail.user.email }}</template>
                      <template v-if="userDetail.user.telegram_id"> · tg {{ userDetail.user.telegram_id }}</template>
                      · с {{ shortDate(userDetail.user.created_at) }}
                    </p>
                  </div>
                </div>
                <div v-else>
                  <h2>Карточка клиента</h2>
                </div>
              </div>
              <div v-if="userDetail?.user" class="users-toolbar user-detail-actions">
                <div class="periods">
                  <button
                    v-for="opt in periodOptions"
                    :key="'ud-' + opt.days"
                    type="button"
                    :class="{ on: userDetailPeriod === opt.days }"
                    @click="setUserDetailPeriod(opt.days)"
                  >
                    {{ opt.label }}
                  </button>
                </div>
                <button
                  type="button"
                  class="quiet sm credit-open"
                  :class="{ busy: userCreditBusy[userDetail.user.id] }"
                  :disabled="!!userCreditBusy[userDetail.user.id]"
                  @click="openCreditModal(userDetail.user)"
                >
                  <AppIcon name="plus" :size="13" />
                  ±$
                </button>
                <button
                  v-if="userDetail.user.blocked"
                  type="button"
                  class="quiet sm"
                  @click="unblockUser(userDetail.user)"
                >
                  Разблок.
                </button>
                <button
                  v-else
                  type="button"
                  class="quiet sm access-block"
                  @click="blockUser(userDetail.user)"
                >
                  Блок
                </button>
              </div>
            </div>

            <div v-if="userDetailLoading && !userDetail" class="user-detail-boot muted">Загрузка карточки…</div>
            <p v-else-if="userDetailError" class="error">{{ userDetailError }}</p>

            <template v-else-if="userDetail">
              <div class="user-detail-badges">
                <span v-if="userDetail.summary.has_paid" class="badge ok">оплата</span>
                <span v-else class="badge neutral">без оплаты</span>
                <span v-if="userDetail.user.offer_accepted" class="badge ok">оферта</span>
                <span v-else class="badge warn">оферта не принята</span>
                <span v-if="userDetail.user.blocked" class="badge bad">блок</span>
                <span v-else class="badge ok">активен</span>
                <span
                  v-if="userDetail.user.nudge_topup_sent_at"
                  class="badge mail"
                  :title="formatRecentAt(userDetail.user.nudge_topup_sent_at)"
                >письмо · топап</span>
                <span v-if="userDetail.user.referral_token" class="badge neutral">
                  ref {{ userDetail.user.referral_token }}
                </span>
              </div>

              <div class="user-kpi-grid">
                <div class="user-kpi">
                  <span>Баланс</span>
                  <b>{{ usd(userDetail.summary.balance_usd) }}</b>
                </div>
                <div class="user-kpi">
                  <span>Оплачено</span>
                  <b>{{ usd(userDetail.summary.paid_usd) }}</b>
                  <em>{{ rub(userDetail.summary.paid_rub) }} · {{ userDetail.summary.topups_paid }} опл.</em>
                </div>
                <div class="user-kpi">
                  <span>Бонус</span>
                  <b>{{ usd(userDetail.summary.bonus_usd) }}</b>
                </div>
                <div class="user-kpi">
                  <span>Расход всего</span>
                  <b>{{ usdApiReal(userDetail.summary.spend_usd, userDetail.summary.spend_real_usd) }}</b>
                  <em>{{ userDetail.summary.requests_total }} запр.</em>
                </div>
                <div class="user-kpi">
                  <span>Расход за период</span>
                  <b>{{ usdApiReal(userDetail.summary.spend_period_usd, userDetail.summary.spend_period_real_usd) }}</b>
                  <em>{{ userDetail.summary.requests_period }} запр.</em>
                </div>
                <div class="user-kpi">
                  <span>Поддержка</span>
                  <b>{{ userDetail.summary.support_messages }}</b>
                  <em>{{ userDetail.summary.support_from_user }} ↔ {{ userDetail.summary.support_from_staff }}</em>
                </div>
              </div>

              <div class="user-detail-grid">
                <AdminChart
                  title="Расход по дням"
                  tone="spend"
                  :subtitle="userDetailSpendChart.subtitle"
                  :total-label="userDetailSpendChart.totalLabel"
                  :bars="userDetailSpendChart.bars"
                  :ticks="userDetailSpendChart.ticks"
                />

                <div class="user-info-card">
                  <h3>Профиль</h3>
                  <dl class="user-dl">
                    <div><dt>Канал</dt><dd>{{ userDetail.user.channel === 'telegram' ? 'Telegram' : 'Сайт' }}</dd></div>
                    <div><dt>Email</dt><dd>{{ userDetail.user.email || '—' }}</dd></div>
                    <div><dt>Username</dt><dd>{{ userDetail.user.username ? '@' + userDetail.user.username : '—' }}</dd></div>
                    <div><dt>Имя</dt><dd>{{ userDetail.user.first_name || '—' }}</dd></div>
                    <div><dt>Оферта</dt><dd>{{ formatRecentAt(userDetail.user.offer_accepted_at) }}</dd></div>
                    <div><dt>Первый API</dt><dd>{{ formatRecentAt(userDetail.summary.first_usage_at) }}</dd></div>
                    <div><dt>Последний API</dt><dd>{{ formatRecentAt(userDetail.summary.last_usage_at) }}</dd></div>
                    <div><dt>Тема TG</dt><dd>{{ userDetail.user.support_telegram_topic_id || '—' }}</dd></div>
                    <div v-if="userDetail.user.blocked_reason">
                      <dt>Причина блока</dt>
                      <dd>{{ userDetail.user.blocked_reason }}</dd>
                    </div>
                  </dl>
                </div>
              </div>

              <div class="user-detail-grid">
                <div>
                  <h3>Модели</h3>
                  <div class="table-wrap user-detail-table-wrap">
                    <table class="user-detail-table">
                      <thead>
                        <tr>
                          <th>Модель</th>
                          <th class="num">Расход</th>
                          <th class="num">Запросы</th>
                          <th class="num">Токены</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-if="!userDetail.models.length" class="empty">
                          <td colspan="4">Нет расхода за период</td>
                        </tr>
                        <tr v-for="row in userDetail.models" :key="row.model">
                          <td class="model">{{ row.model }}</td>
                          <td class="num">{{ usdApiReal(row.usd, row.real_usd) }}</td>
                          <td class="num">{{ row.requests }}</td>
                          <td class="num">{{ row.tokens }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
                <div>
                  <h3>Уведомления</h3>
                  <div class="user-notify-grid">
                    <div class="user-notify" :class="{ on: userDetail.user.notify_topup }">
                      <span>Пополнение</span>
                      <b>{{ userDetail.user.notify_topup ? 'вкл' : 'выкл' }}</b>
                    </div>
                    <div class="user-notify" :class="{ on: userDetail.user.notify_low_balance }">
                      <span>Низкий баланс</span>
                      <b>{{ userDetail.user.notify_low_balance ? 'вкл' : 'выкл' }}</b>
                    </div>
                    <div class="user-notify" :class="{ on: userDetail.user.notify_limit_exhausted }">
                      <span>Лимит ключа</span>
                      <b>{{ userDetail.user.notify_limit_exhausted ? 'вкл' : 'выкл' }}</b>
                    </div>
                    <div class="user-notify" :class="{ on: userDetail.user.notify_spend }">
                      <span>Расход</span>
                      <b>{{ userDetail.user.notify_spend ? 'вкл' : 'выкл' }}</b>
                    </div>
                    <div class="user-notify" :class="{ on: userDetail.user.notify_support_email }">
                      <span>Ответы поддержки</span>
                      <b>{{ userDetail.user.notify_support_email ? 'вкл' : 'выкл' }}</b>
                    </div>
                  </div>
                  <dl class="user-dl mail-dl">
                    <div><dt>Nudge топап</dt><dd>{{ formatRecentAt(userDetail.user.nudge_topup_sent_at) }}</dd></div>
                    <div><dt>Оферта mail</dt><dd>{{ formatRecentAt(userDetail.user.offer_reminder_sent_at) }}</dd></div>
                    <div><dt>Support mail</dt><dd>{{ formatRecentAt(userDetail.user.support_mail_sent_at) }}</dd></div>
                    <div><dt>Low balance</dt><dd>{{ formatRecentAt(userDetail.user.low_balance_notified_at) }}</dd></div>
                  </dl>
                </div>
              </div>

              <div class="user-detail-grid user-detail-grid-key">
                <div class="user-key-panel">
                  <h3>API-ключ</h3>
                  <div v-if="userDetailActiveKey" class="user-key-card">
                    <div class="user-key-main">
                      <button
                        type="button"
                        class="key-copy user-key-copy"
                        :class="{ on: copiedUserKeys[userDetail.user.id], busy: userKeyCopyBusy[userDetail.user.id] }"
                        :disabled="!!userKeyCopyBusy[userDetail.user.id]"
                        :title="copiedUserKeys[userDetail.user.id] ? 'Скопировано' : 'Скопировать токен'"
                        @click="copyUserKey({ id: userDetail.user.id, key_prefix: userDetailActiveKey.prefix })"
                      >
                        <code>{{ userDetailActiveKey.prefix || '—' }}…</code>
                        <span class="key-copy-hint">{{ copiedUserKeys[userDetail.user.id] ? 'ok' : 'copy' }}</span>
                      </button>
                      <span class="badge" :class="userDetailActiveKey.active ? 'ok' : 'neutral'">
                        {{ userDetailActiveKey.active ? 'активен' : 'отозван' }}
                      </span>
                    </div>
                    <dl class="user-key-meta">
                      <div>
                        <dt>Квота</dt>
                        <dd>{{ usd(userDetailActiveKey.quota_usd) }}</dd>
                      </div>
                      <div>
                        <dt>Создан</dt>
                        <dd>{{ formatRecentAt(userDetailActiveKey.created_at) }}</dd>
                      </div>
                    </dl>
                  </div>
                  <p v-else class="muted user-key-empty">Ключа нет</p>
                </div>
                <div>
                  <h3>Пополнения</h3>
                  <div class="table-wrap user-detail-table-wrap">
                    <table class="user-detail-table">
                      <thead>
                        <tr>
                          <th>#</th>
                          <th class="num">Сумма</th>
                          <th>Статус</th>
                          <th class="date">Дата</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-if="!userDetail.topups.length" class="empty">
                          <td colspan="4">Пока пусто</td>
                        </tr>
                        <tr v-for="row in userDetail.topups" :key="row.id">
                          <td class="id">{{ row.id }}</td>
                          <td class="num">
                            {{ usd(row.amount_usd) }}
                            <span v-if="row.bonus_usd" class="muted"> +{{ usd(row.bonus_usd) }}</span>
                            <div class="muted tiny">{{ rub(row.amount_rub) }}</div>
                          </td>
                          <td>
                            <span class="badge" :class="statusBadgeClass(row.status)">
                              {{ topupStatusLabel(row.status) }}
                            </span>
                          </td>
                          <td class="date">{{ formatRecentAt(row.decided_at || row.created_at) }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>

              <div class="user-detail-grid">
                <div>
                  <div class="user-ledger-head">
                    <h3>Журнал <span class="muted tiny">{{ filteredUserLedger.length }} / {{ userDetail.ledger.length }}</span></h3>
                    <button type="button" class="quiet sm" @click="openUserLedger(userDetail.user.id)">
                      В транзакциях
                    </button>
                  </div>
                  <div class="user-ledger-tools">
                    <label class="ledger-search">
                      <AppIcon name="search" :size="15" />
                      <input v-model="userLedgerSearch" type="search" placeholder="Поиск по заметке или сумме…">
                    </label>
                    <div class="ledger-kind-filters compact" role="tablist" aria-label="Тип операции">
                      <button
                        type="button"
                        role="tab"
                        :class="{ on: !userLedgerKind }"
                        :aria-selected="!userLedgerKind"
                        @click="userLedgerKind = ''"
                      >Все</button>
                      <button
                        v-for="opt in ledgerKindOptions"
                        :key="opt.value"
                        type="button"
                        role="tab"
                        :class="{ on: userLedgerKind === opt.value }"
                        :aria-selected="userLedgerKind === opt.value"
                        @click="userLedgerKind = opt.value"
                      >{{ opt.label }}</button>
                    </div>
                  </div>
                  <div class="table-wrap user-detail-table-wrap user-ledger-table-wrap">
                    <table class="user-detail-table">
                      <thead>
                        <tr>
                          <th>Тип</th>
                          <th class="num">Сумма</th>
                          <th>Заметка</th>
                          <th class="date">Дата</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-if="!filteredUserLedger.length" class="empty">
                          <td colspan="4">{{ userDetail.ledger.length ? 'Ничего не найдено' : 'Пока пусто' }}</td>
                        </tr>
                        <tr v-for="row in filteredUserLedger" :key="row.id">
                          <td>
                            <span class="ledger-kind" :class="ledgerKindClass(row.kind)">
                              {{ ledgerKindLabel(row.kind) }}
                            </span>
                          </td>
                          <td class="num" :class="ledgerAmountClass(row)">{{ ledgerAmountUsd(row) }}</td>
                          <td class="note muted">{{ ledgerNoteText(row) || '—' }}</td>
                          <td class="date">{{ formatRecentAt(row.created_at) }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
                <div>
                  <h3>Последние запросы</h3>
                  <div class="table-wrap user-detail-table-wrap">
                    <table class="user-detail-table">
                      <thead>
                        <tr>
                          <th>Модель</th>
                          <th class="num">$</th>
                          <th class="num">Токены</th>
                          <th class="date">Время</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr v-if="!userDetail.recent_usage.length" class="empty">
                          <td colspan="4">Пока пусто</td>
                        </tr>
                        <tr v-for="(row, idx) in userDetail.recent_usage" :key="row.request_id || idx">
                          <td class="model">{{ row.model }}</td>
                          <td class="num">{{ usdApiReal(row.usd, row.real_usd) }}</td>
                          <td class="num">{{ row.tokens }}</td>
                          <td class="date">{{ formatRecentAt(row.created_at) }}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>

              <div class="block">
                <h3>Переписка поддержки</h3>
                <div v-if="!userDetail.support_messages.length" class="muted">Сообщений нет</div>
                <div v-else class="user-support-feed">
                  <div
                    v-for="msg in userDetail.support_messages"
                    :key="msg.id"
                    class="user-support-msg"
                    :class="msg.author"
                  >
                    <div class="user-support-meta">
                      <b>{{ msg.author === 'staff' ? 'Саппорт' : 'Клиент' }}</b>
                      <span class="muted">{{ formatRecentAt(msg.created_at) }} · {{ msg.source }}</span>
                    </div>
                    <p v-if="msg.body">{{ msg.body }}</p>
                    <div v-if="msg.attachments?.length" class="support-shots">
                      <SupportShot
                        v-for="file in msg.attachments"
                        :key="file.id"
                        :src="`/api/admin/support/files/${file.id}`"
                        :headers="supportFileHeaders()"
                        :alt="file.name || 'Скриншот'"
                      />
                    </div>
                  </div>
                </div>
              </div>
            </template>
          </template>

          <template v-else>
            <div class="panel-head users-head">
              <div>
                <h2>Пользователи</h2>
                <p class="muted users-sub">Клиенты Telegram и сайта · клик по имени открывает аналитику</p>
              </div>
              <div class="users-toolbar">
                <label class="users-search">
                  <AppIcon name="search" :size="15" />
                  <input
                    v-model="usersSearch"
                    type="search"
                    placeholder="Поиск по клиенту, email или ID…"
                  >
                </label>
                <span class="stat-line">Всего: <strong>{{ users.length }}</strong></span>
              </div>
            </div>
            <div class="table-wrap users-table-wrap">
              <table class="users-table">
                <thead>
                  <tr>
                    <th>Клиент</th>
                    <th class="num">Баланс</th>
                    <th>Ключ</th>
                    <th>Регистрация</th>
                    <th>Доступ</th>
                    <th class="actions">Действия</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-if="!filteredUsers.length" class="empty">
                    <td colspan="6">{{ users.length ? 'Ничего не найдено' : 'Пока пусто' }}</td>
                  </tr>
                  <tr
                    v-for="item in filteredUsers"
                    :key="item.id"
                    class="user-row"
                    :class="{ paid: item.has_paid, blocked: item.blocked }"
                  >
                    <td>
                      <button type="button" class="user-open" @click="openUserDetail(item)">
                        <div class="user-cell">
                          <span
                            class="user-channel"
                            :class="item.channel === 'telegram' ? 'tg' : 'web'"
                            :title="item.channel === 'telegram' ? 'Telegram' : 'Сайт'"
                          >
                            <AppIcon :name="item.channel === 'telegram' ? 'telegram' : 'mail'" :size="14" />
                          </span>
                          <div class="user-meta">
                            <span class="user-name">{{ person(item) }}</span>
                            <span class="user-badges">
                              <span v-if="item.has_paid" class="badge ok">оплата</span>
                              <span v-else class="badge neutral">без оплаты</span>
                              <span
                                v-if="item.nudge_topup_sent_at"
                                class="badge mail"
                                :title="'Письмо «не пополнил»: ' + formatRecentAt(item.nudge_topup_sent_at)"
                              >письмо · топап</span>
                              <span v-if="item.blocked" class="badge bad">блок</span>
                            </span>
                          </div>
                        </div>
                      </button>
                    </td>
                    <td class="num balance">{{ usd(item.balance_usd) }}</td>
                    <td class="key-cell">
                      <button
                        v-if="item.key_prefix"
                        type="button"
                        class="key-copy"
                        :class="{ on: copiedUserKeys[item.id], busy: userKeyCopyBusy[item.id] }"
                        :disabled="!!userKeyCopyBusy[item.id]"
                        :title="copiedUserKeys[item.id] ? 'Скопировано' : 'Скопировать токен'"
                        @click="copyUserKey(item)"
                      >
                        <code>{{ item.key_prefix }}…</code>
                        <span class="key-copy-hint">{{ copiedUserKeys[item.id] ? 'ok' : 'copy' }}</span>
                      </button>
                      <span v-else class="muted">—</span>
                    </td>
                    <td class="date nowrap muted">{{ shortDate(item.created_at) }}</td>
                    <td>
                      <span class="access-status" :class="item.blocked ? 'off' : 'on'">
                        {{ item.blocked ? 'Заблок.' : 'Активен' }}
                      </span>
                    </td>
                    <td class="actions">
                      <div class="user-actions" :class="{ open: userActionsId === item.id }">
                        <button
                          type="button"
                          class="quiet sm user-actions-btn"
                          :aria-expanded="userActionsId === item.id"
                          aria-haspopup="menu"
                          @click.stop="toggleUserActions(item.id)"
                        >
                          Действия
                          <AppIcon name="chevron" :size="14" />
                        </button>
                        <div
                          v-if="userActionsId === item.id"
                          class="user-actions-menu"
                          role="menu"
                          @click.stop
                        >
                          <button
                            type="button"
                            role="menuitem"
                            :disabled="!!userCreditBusy[item.id]"
                            @click="runUserAction(() => openCreditModal(item))"
                          >
                            <AppIcon name="plus" :size="14" />
                            Изменить баланс
                          </button>
                          <button
                            v-if="item.blocked"
                            type="button"
                            role="menuitem"
                            @click="runUserAction(() => unblockUser(item))"
                          >
                            Разблокировать
                          </button>
                          <button
                            v-else
                            type="button"
                            role="menuitem"
                            @click="runUserAction(() => blockUser(item))"
                          >
                            Заблокировать
                          </button>
                          <button
                            type="button"
                            role="menuitem"
                            class="danger"
                            @click="runUserAction(() => deleteUser(item))"
                          >
                            <AppIcon name="trash" :size="14" />
                            Удалить
                          </button>
                        </div>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </section>

        <section v-show="activeTab === 'balances'" class="panel tab-balances">
          <div class="panel-head ledger-head">
            <div>
              <h2>Балансы</h2>
              <p class="muted ledger-sub">
                Сверка каждого клиента: баланс в сервисе (API-$) ↔ остаток ключа у router.cheap (реальные $ × курс ключа)
              </p>
            </div>
            <div class="balances-actions">
              <span v-if="balancesLoadedAt" class="muted">Обновлено в {{ balancesLoadedAt }}</span>
              <button type="button" class="quiet sm" :disabled="balancesLoading" @click="loadBalances()">
                {{ balancesLoading && !balancesSyncing ? 'Проверяем…' : 'Проверить' }}
              </button>
              <button type="button" class="sm" :disabled="balancesLoading" @click="loadBalances({ sync: true })">
                {{ balancesSyncing ? 'Синхронизируем…' : 'Синхронизировать и проверить' }}
              </button>
            </div>
          </div>

          <p v-if="balancesError" class="notice bad">{{ balancesError }}</p>
          <p v-if="!balances && balancesLoading" class="muted">Опрашиваем ключи у router.cheap…</p>

          <template v-if="balances">
            <div class="ledger-checks">
              <div
                v-for="card in balanceCards"
                :key="card.label"
                class="ledger-check"
                :class="card.tone || (card.ok ? 'ok' : 'bad')"
              >
                <span class="ledger-check-label">{{ card.label }}</span>
                <b class="ledger-check-value">{{ card.value }}</b>
                <small v-if="card.hint" class="ledger-check-hint">{{ card.hint }}</small>
              </div>
            </div>

            <details class="balances-legend">
              <summary>Как читать таблицу</summary>
              <ul>
                <li><b>Баланс клиента</b> — сколько API-$ видит клиент в сервисе.</li>
                <li><b>Ключ у router.cheap</b> — остаток квоты ключа: сверху в API-$ (× курс ключа), снизу в реальных $ кабинета. Должен совпадать с балансом клиента (допуск ${{ balances.tolerance_usd }}).</li>
                <li><b>Курс ключа</b> — по какому курсу выставлен ключ. Должен совпадать с курсом в настройках; «1:1 старый» — ключ ещё не переведён (переведёт ближайшая синхронизация).</li>
                <li><b>Списано / журнал</b> — сколько реальных $ router.cheap списал с ключа за всё время и сколько реальных $ записано в журнале запросов. Совпадают — значит router.cheap списывает ключ в тех же единицах, что пишет в журнал.</li>
                <li><b>Последний запрос</b> — во сколько раз API-$ клиента больше реальных $ в последнем запросе. После перехода должно быть равно курсу.</li>
                <li>Замороженный ключ: квота у поставщика 0, баланс хранится в сервисе — это норма.</li>
              </ul>
            </details>

            <div class="ledger-list">
              <div class="ledger-list-head">
                <h3>Ключи клиентов</h3>
                <div class="ledger-list-tools">
                  <label class="ledger-search">
                    <AppIcon name="search" :size="15" />
                    <input v-model="balancesSearch" type="search" placeholder="Клиент, id или префикс ключа…">
                  </label>
                  <label class="ledger-user-filter">
                    <select v-model="balancesFilter" aria-label="Фильтр">
                      <option value="problems">Только с замечаниями</option>
                      <option value="active">Активные с балансом</option>
                      <option value="all">Все ключи</option>
                    </select>
                  </label>
                </div>
              </div>
              <div class="table-wrap">
                <table class="balances-table">
                  <thead>
                    <tr>
                      <th>Клиент</th>
                      <th class="num">Баланс клиента</th>
                      <th class="num">Ключ у router.cheap</th>
                      <th class="num">Разница</th>
                      <th class="num">Курс ключа</th>
                      <th class="num">Списано / журнал</th>
                      <th class="num">Последний запрос</th>
                      <th>Проверка</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-if="!filteredBalanceItems.length" class="empty">
                      <td colspan="8">
                        {{ balancesFilter === 'problems' ? 'Замечаний нет — все ключи сходятся' : 'Пусто' }}
                      </td>
                    </tr>
                    <tr
                      v-for="item in filteredBalanceItems"
                      :key="item.key_id"
                      :class="{ 'row-alert': item.tone === 'bad' }"
                    >
                      <td>
                        <button type="button" class="link-btn" @click="openBalanceUser(item.user_id)">
                          {{ item.person }}
                        </button>
                        <div class="muted small">
                          #{{ item.user_id }} · {{ item.prefix || 'ключ ' + item.upstream_id }}
                          <span v-if="item.frozen" class="badge neutral">заморожен</span>
                          <span v-if="item.blocked" class="badge bad">заблокирован</span>
                          <span v-if="item.enabled === false && !item.blocked" class="badge warn">выключен</span>
                        </div>
                      </td>
                      <td class="num"><b>{{ usd4(item.local_usd) }}</b></td>
                      <td class="num">
                        <template v-if="item.remain_real_usd != null">
                          <b>{{ usd4(item.remain_api_usd) }}</b>
                          <div class="muted small">{{ usd4(item.remain_real_usd) }} real</div>
                        </template>
                        <span v-else class="muted">—</span>
                      </td>
                      <td class="num">
                        <span v-if="item.frozen" class="muted">—</span>
                        <span
                          v-else-if="item.diff_usd != null"
                          :class="Math.abs(item.diff_usd) > balances.tolerance_usd ? 'diff-bad' : 'diff-ok'"
                        >
                          {{ Math.abs(item.diff_usd) > balances.tolerance_usd ? usd4(item.diff_usd) : '✓' }}
                        </span>
                      </td>
                      <td class="num">
                        <span v-if="item.key_rate == null" class="badge warn">1:1 старый</span>
                        <span v-else :class="item.key_rate === balances.rate ? 'diff-ok' : 'diff-bad'">
                          × {{ item.key_rate }}
                        </span>
                      </td>
                      <td class="num">
                        <template v-if="item.used_real_usd != null">
                          {{ usd4(item.used_real_usd) }}
                          <div class="muted small">журнал {{ usd4(item.log_real_usd) }} · {{ item.requests }} запр.</div>
                        </template>
                        <span v-else class="muted">—</span>
                      </td>
                      <td class="num">
                        <template v-if="item.last_request_rate != null">
                          <span :class="Math.abs(item.last_request_rate - balances.rate) < 0.01 ? 'diff-ok' : 'diff-warn'">
                            × {{ item.last_request_rate }}
                          </span>
                          <div class="muted small">{{ formatRecentAt(item.last_request_at) }}</div>
                        </template>
                        <span v-else class="muted">нет запросов</span>
                      </td>
                      <td class="balances-checks">
                        <span v-if="!item.checks.length" class="badge ok">Сходится</span>
                        <div v-for="(check, i) in item.checks" :key="i" :class="['check-line', check.tone]">
                          {{ check.text }}
                        </div>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>

            <div v-if="balances.keyless.length" class="ledger-list">
              <div class="ledger-list-head">
                <h3>Баланс без ключа</h3>
                <span class="muted">Деньги лежат только в сервисе — ключ создастся по текущему курсу</span>
              </div>
              <div class="table-wrap">
                <table>
                  <thead>
                    <tr><th>Клиент</th><th class="num">Баланс</th></tr>
                  </thead>
                  <tbody>
                    <tr v-for="item in balances.keyless" :key="item.user_id">
                      <td>{{ item.person }} <span class="muted">#{{ item.user_id }}</span></td>
                      <td class="num">{{ usd4(item.local_usd) }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>
        </section>

        <section v-show="activeTab === 'referrals'" class="panel tab-referrals">
          <div class="panel-head">
            <h2>Рефералы</h2>
            <button type="button" @click="openReferralModal">Создать токен</button>
          </div>
          <div class="inline-form referral-toolbar">
            <input
              v-model="groupName"
              placeholder="Название группы"
              maxlength="64"
              @keydown.enter="createReferralGroup"
            >
            <button type="button" class="quiet sm" @click="createReferralGroup">Создать группу</button>
            <label class="support-filter referral-user-filter">
              <input v-model="referralShowUserTokens" type="checkbox">
              Токены пользователей
              <span v-if="referralUserItems.length" class="badge neutral">{{ referralUserItems.length }}</span>
            </label>
            <span v-if="groupError" class="error">{{ groupError }}</span>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Токен / группа</th>
                  <th class="num" title="Клики по ссылке">Переходы</th>
                  <th class="num" title="Регистрации с этим токеном">Регистр.</th>
                  <th class="num" title="Оплаты">Оплат</th>
                  <th class="num">CR</th>
                  <th class="num">Сумма</th>
                  <th class="referral-copy"></th>
                  <th class="referral-created">Создан</th>
                  <th class="referral-group">Группа</th>
                  <th class="referral-delete"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-if="referralRows.length === 1 && referralRows[0].type === 'empty'" class="empty">
                  <td colspan="10">Пока нет групп и токенов</td>
                </tr>
                <template v-for="(row, index) in referralRows" :key="index">
                  <tr
                    v-if="row.type === 'group'"
                    class="referral-group-row"
                    @click="toggleReferralGroup(row.group.id)"
                  >
                    <td>
                      <span class="referral-name">
                        <span class="referral-toggle">{{ row.expanded ? '▾' : '▸' }}</span>
                        <span>{{ row.group.name }}</span>
                        <span class="referral-count">{{ row.count }}</span>
                      </span>
                    </td>
                    <td class="num">{{ row.stats.visits }}</td>
                    <td class="num">{{ row.stats.offers_accepted }}</td>
                    <td class="num">{{ row.stats.payments }}</td>
                    <td class="num">{{ conversion(row.stats.payment_conversion, row.stats.visits) }}</td>
                    <td class="num">{{ referralTopupText(row.stats) }}</td>
                    <td class="referral-copy"></td>
                    <td class="referral-created">{{ shortDate(row.group.created_at) }}</td>
                    <td class="referral-group"></td>
                    <td class="referral-delete">
                      <button
                        type="button"
                        class="danger sm"
                        @click.stop="deleteReferralGroup(row.group)"
                      >
                        Удалить
                      </button>
                    </td>
                  </tr>
                  <tr v-else-if="row.type === 'section'" class="referral-section-row">
                    <td>{{ row.title }}</td>
                    <td class="num">{{ row.stats.visits }}</td>
                    <td class="num">{{ row.stats.offers_accepted }}</td>
                    <td class="num">{{ row.stats.payments }}</td>
                    <td class="num">{{ conversion(row.stats.payment_conversion, row.stats.visits) }}</td>
                    <td class="num">{{ referralTopupText(row.stats) }}</td>
                    <td class="referral-copy"></td>
                    <td class="referral-created"></td>
                    <td class="referral-group"></td>
                    <td class="referral-delete"></td>
                  </tr>
                  <tr v-else-if="row.type === 'token'" class="referral-token-row">
                    <td>
                      <code>{{ row.item.token }}</code>
                      <span v-if="row.item.system" class="badge ok referral-system">сайт</span>
                      <span v-else-if="row.item.is_user" class="badge neutral referral-system">пользователь</span>
                      <span v-if="row.item.is_user && row.item.owner_label" class="muted small referral-owner">
                        {{ row.item.owner_label }}
                      </span>
                    </td>
                    <td class="num">{{ row.item.visits || 0 }}</td>
                    <td class="num">{{ row.item.offers_accepted || 0 }}</td>
                    <td class="num">{{ row.item.payments || 0 }}</td>
                    <td class="num">{{ conversion(row.item.payment_conversion, row.item.visits) }}</td>
                    <td class="num">{{ referralTopupText(row.item) }}</td>
                    <td class="referral-copy">
                      <div class="referral-copy-actions">
                        <button
                          v-if="referralSiteUrl(row.item.token)"
                          type="button"
                          class="quiet sm icon-btn"
                          title="Скопировать ссылку на сайт"
                          aria-label="Скопировать ссылку на сайт"
                          @click.stop="copyReferralUrl(row.item, 'site')"
                        >
                          <svg v-if="!copiedReferralIds[`${row.item.id}:site`]" viewBox="0 0 24 24" aria-hidden="true">
                            <path fill="currentColor" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm7.4 9h-3.1a15 15 0 0 0-1.3-5.2A8.05 8.05 0 0 1 19.4 11ZM12 4c.9 0 2.2 1.8 2.9 5H9.1C9.8 5.8 11.1 4 12 4ZM4.6 13h3.1c.2 1.9.7 3.7 1.3 5.2A8.05 8.05 0 0 1 4.6 13Zm3.1-2H4.6a8.05 8.05 0 0 1 4.4-5.2A15 15 0 0 0 7.7 11Zm1.4 2h5.8c-.3 1.8-.9 3.5-1.6 4.7-.4.7-.9 1.3-1.3 1.3s-.9-.6-1.3-1.3c-.7-1.2-1.3-2.9-1.6-4.7Zm5.8-2H9.1c.3-1.8.9-3.5 1.6-4.7.4-.7.9-1.3 1.3-1.3s.9.6 1.3 1.3c.7 1.2 1.3 2.9 1.6 4.7Zm.7 7.2c.6-1.5 1.1-3.3 1.3-5.2h3.1a8.05 8.05 0 0 1-4.4 5.2Z"/>
                          </svg>
                          <span v-else aria-hidden="true">✓</span>
                        </button>
                        <button
                          v-if="referralTelegramUrl(row.item.token)"
                          type="button"
                          class="quiet sm icon-btn"
                          title="Скопировать ссылку в Telegram"
                          aria-label="Скопировать ссылку в Telegram"
                          @click.stop="copyReferralUrl(row.item, 'tg')"
                        >
                          <svg v-if="!copiedReferralIds[`${row.item.id}:tg`]" viewBox="0 0 24 24" aria-hidden="true">
                            <path fill="currentColor" d="M21.7 4.3c.3-.9-.4-1.5-1.2-1.2L2.9 9.8c-.9.3-.9 1.1-.2 1.4l4.7 1.5 1.8 5.6c.2.7 1.1.9 1.6.4l2.6-2.5 4.9 3.6c.7.5 1.6.1 1.8-.7l2.8-14.8ZM8.9 12.7l8.5-5.3c.3-.2.7.2.4.5l-7 6.7-.3 3.1-1.6-5Z"/>
                          </svg>
                          <span v-else aria-hidden="true">✓</span>
                        </button>
                      </div>
                    </td>
                    <td class="referral-created">{{ shortDate(row.item.created_at) }}</td>
                    <td class="referral-group">
                      <select
                        v-if="!row.item.is_user"
                        :value="row.item.group_id ? String(row.item.group_id) : ''"
                        @change="updateReferralGroup(row.item, $event)"
                        @click.stop
                      >
                        <option value="">Без группы</option>
                        <option v-for="group in referralGroups" :key="group.id" :value="String(group.id)">
                          {{ group.name }}
                        </option>
                      </select>
                      <span v-else class="muted small">—</span>
                    </td>
                    <td class="referral-delete">
                      <button
                        v-if="!row.item.system && !row.item.is_user"
                        type="button"
                        class="danger sm"
                        @click.stop="deleteReferral(row.item)"
                      >Удалить</button>
                      <span v-else-if="row.item.system" class="muted small">системный</span>
                      <span v-else class="muted small">пользователь</span>
                    </td>
                  </tr>
                </template>
              </tbody>
            </table>
          </div>
        </section>

        <section v-show="activeTab === 'proxy'" class="panel tab-proxy">
          <div class="panel-head ledger-head">
            <div>
              <h2>Прокси</h2>
              <p class="muted ledger-sub">
                Свой сервер с доменом сервиса: клиенты ходят на него, а он прозрачно пересылает запросы в router.cheap.
              </p>
            </div>
            <div class="balances-actions">
              <span v-if="proxy.state" class="badge" :class="proxy.state.enabled ? 'ok' : 'neutral'">
                {{ proxy.state.enabled ? 'включён' : 'выключен' }}
              </span>
              <button type="button" class="quiet sm" :disabled="proxy.loading" @click="proxy.load()">
                {{ proxy.loading ? 'Загружаем…' : 'Обновить' }}
              </button>
            </div>
          </div>

          <p v-if="proxy.error" class="notice bad">{{ proxy.error }}</p>
          <p v-if="proxy.notice" class="notice ok">{{ proxy.notice }}</p>
          <p v-if="!proxy.state && proxy.loading" class="muted">Загружаем…</p>

          <div v-if="proxy.state" class="settings-grid">
            <div class="settings-block wide">
              <h3>Адрес для клиентов</h3>
              <div class="proxy-urls">
                <div class="proxy-url" :class="{ on: proxy.state.enabled }">
                  <span class="ledger-check-label">Сейчас клиенты получают</span>
                  <code>{{ proxy.state.client_base_url }}</code>
                </div>
                <div class="proxy-url">
                  <span class="ledger-check-label">Прокси</span>
                  <code>{{ proxy.state.proxy_url || 'домен не указан' }}</code>
                </div>
                <div class="proxy-url">
                  <span class="ledger-check-label">router.cheap напрямую</span>
                  <code>{{ proxy.state.upstream_url }}</code>
                </div>
              </div>
              <p class="muted proxy-hint">
                Включение меняет адрес на сайте, в боте, письмах и в установщиках. Ключи у всех те же, старый адрес
                router.cheap продолжает работать — уже настроенным клиентам ничего менять не нужно.
                Включить можно только после успешной проверки.
              </p>
              <div class="row">
                <button
                  v-if="!proxy.state.enabled"
                  type="button"
                  :disabled="!!proxy.busy || !proxy.state.domain || proxy.dirty"
                  @click="proxy.setEnabled(true)"
                >
                  {{ proxy.busy === 'enable' ? 'Проверяем…' : 'Включить прокси для клиентов' }}
                </button>
                <button
                  v-else
                  type="button"
                  class="danger"
                  :disabled="!!proxy.busy"
                  @click="proxy.setEnabled(false)"
                >
                  {{ proxy.busy === 'enable' ? 'Выключаем…' : 'Выключить (вернуть router.cheap)' }}
                </button>
              </div>
            </div>

            <div class="settings-block">
              <h3>1. Домен и сервер</h3>
              <label for="proxy-domain">Домен прокси</label>
              <input id="proxy-domain" v-model="proxy.form.domain" placeholder="api.market-aii.ru" autocomplete="off">
              <label for="proxy-host">IP или адрес сервера (SSH)</label>
              <input id="proxy-host" v-model="proxy.form.ssh_host" placeholder="203.0.113.10" autocomplete="off">
              <div class="proxy-ssh-row">
                <div>
                  <label for="proxy-port">Порт SSH</label>
                  <input id="proxy-port" v-model.number="proxy.form.ssh_port" type="number" min="1" max="65535">
                </div>
                <div>
                  <label for="proxy-user">Пользователь</label>
                  <input id="proxy-user" v-model="proxy.form.ssh_user" placeholder="root" autocomplete="off">
                </div>
              </div>
              <p class="muted proxy-hint">
                В DNS домена создайте <b>A-запись</b>: <code>{{ proxy.form.domain || 'api.example.ru' }}</code> →
                IP сервера. Порты 80 и 443 на сервере должны быть свободны — Caddy сам получит сертификат HTTPS.
                Смена домена выключает прокси до новой проверки.
              </p>
              <div class="row">
                <button type="button" :disabled="!!proxy.busy || !proxy.dirty" @click="proxy.save()">
                  {{ proxy.busy === 'save' ? 'Сохраняем…' : 'Сохранить' }}
                </button>
                <span v-if="proxy.dirty" class="muted">Есть несохранённые изменения</span>
              </div>
            </div>

            <div class="settings-block">
              <h3>2. SSH-ключ</h3>
              <template v-if="proxy.state.ssh_public_key">
                <label for="proxy-pubkey">Публичный ключ админки</label>
                <textarea id="proxy-pubkey" class="proxy-code" readonly :value="proxy.state.ssh_public_key" rows="3" />
                <div class="row">
                  <button type="button" class="quiet sm" @click="proxy.copy('pub', proxy.state.ssh_public_key)">
                    {{ proxy.copied === 'pub' ? 'Скопировано' : 'Скопировать ключ' }}
                  </button>
                  <button type="button" class="quiet sm" @click="proxy.copy('cmd', proxy.authorizedKeysCommand)">
                    {{ proxy.copied === 'cmd' ? 'Скопировано' : 'Скопировать команду для сервера' }}
                  </button>
                  <button type="button" class="quiet sm" :disabled="!!proxy.busy" @click="proxy.generateKey()">
                    Новый ключ
                  </button>
                </div>
                <p class="muted proxy-hint">
                  Ключ можно прописать на сервере самому (команда выше), либо один раз указать пароль при
                  развёртывании — админка добавит ключ сама, пароль не сохраняется.
                </p>
                <p v-if="proxy.state.ssh_host_key" class="muted proxy-hint">
                  Отпечаток сервера (запомнен при первом подключении): <code>{{ proxy.state.ssh_host_key }}</code>
                </p>
              </template>
              <template v-else>
                <p class="muted">Админка подключается к серверу по своему SSH-ключу. Создайте его.</p>
                <div class="row">
                  <button type="button" :disabled="!!proxy.busy" @click="proxy.generateKey()">
                    {{ proxy.busy === 'key' ? 'Создаём…' : 'Создать SSH-ключ' }}
                  </button>
                </div>
              </template>
            </div>

            <div class="settings-block wide">
              <h3>3. Развёртывание</h3>
              <p class="muted proxy-hint">
                Ставит Caddy на сервер (Debian/Ubuntu), кладёт конфиг и запускает. Повторный запуск безопасен —
                так же обновляется конфиг. Версия конфига: <code>{{ proxy.state.version }}</code>.
              </p>
              <div class="proxy-deploy-row">
                <div>
                  <label for="proxy-password">Пароль сервера (необязательно)</label>
                  <input
                    id="proxy-password"
                    v-model="proxy.password"
                    type="password"
                    placeholder="Только если ключ ещё не прописан"
                    autocomplete="new-password"
                  >
                </div>
                <button
                  type="button"
                  :disabled="!!proxy.busy || proxy.deployRunning || proxy.dirty || !proxy.state.domain || !proxy.state.ssh_host || !proxy.state.ssh_public_key"
                  @click="proxy.startDeploy()"
                >
                  {{ proxy.deployRunning ? 'Разворачиваем…' : 'Развернуть на сервере' }}
                </button>
              </div>
              <div v-if="proxy.deploy.status !== 'idle'" class="proxy-deploy-status">
                <span
                  class="badge"
                  :class="{ ok: proxy.deploy.status === 'ok', bad: proxy.deploy.status === 'error', warn: proxy.deployRunning }"
                >
                  {{ proxy.deployLabel }}
                </span>
                <span class="muted">
                  {{ proxy.formatTime(proxy.deploy.started_at) }}
                  <template v-if="proxy.deploy.finished_at"> — {{ proxy.formatTime(proxy.deploy.finished_at) }}</template>
                </span>
              </div>
              <p v-if="proxy.deploy.error" class="notice bad">{{ proxy.deploy.error }}</p>
              <pre v-if="proxy.deploy.log && proxy.deploy.log.length" class="proxy-log">{{ proxy.deploy.log.join('\n') }}</pre>
            </div>

            <div class="settings-block wide">
              <div class="proxy-check-head">
                <h3>4. Проверка</h3>
                <button
                  type="button"
                  class="quiet sm"
                  :disabled="!!proxy.busy || !proxy.state.domain"
                  @click="proxy.runCheck()"
                >
                  {{ proxy.busy === 'check' ? 'Проверяем…' : 'Проверить' }}
                </button>
              </div>
              <template v-if="proxy.check && proxy.checkFresh">
                <p class="muted proxy-hint">
                  {{ proxy.check.ok ? 'Всё в порядке' : 'Есть проблемы' }} · {{ proxy.formatTime(proxy.check.checked_at) }}
                </p>
                <div class="ledger-checks proxy-checks">
                  <div
                    v-for="item in proxy.check.items"
                    :key="item.id"
                    class="ledger-check"
                    :class="item.tone"
                  >
                    <span class="ledger-check-label">{{ item.label }}</span>
                    <small class="proxy-check-text">{{ item.text }}</small>
                  </div>
                </div>
              </template>
              <p v-else class="muted proxy-hint">Проверка ещё не запускалась для этого домена.</p>
            </div>

            <details class="settings-block wide proxy-config">
              <summary>Конфиг Caddy (для ручной установки)</summary>
              <pre class="proxy-log">{{ proxy.state.caddyfile }}</pre>
              <div class="row">
                <button type="button" class="quiet sm" @click="proxy.copy('caddy', proxy.state.caddyfile)">
                  {{ proxy.copied === 'caddy' ? 'Скопировано' : 'Скопировать конфиг' }}
                </button>
              </div>
            </details>
          </div>
        </section>
      </div>

      <div
        v-if="referralModalOpen"
        class="modal"
        aria-hidden="false"
      >
        <div class="modal-backdrop" @click="closeReferralModal" />
        <div class="modal-box">
          <h2>Новая ссылка</h2>
          <label for="referral-token">Токен</label>
          <input
            id="referral-token"
            v-model="referralToken"
            placeholder="partner_moscow"
            autocomplete="off"
            maxlength="64"
            @keydown.enter="createReferral"
          >
          <label for="referral-group">Группа</label>
          <select id="referral-group" v-model="referralGroupId">
            <option value="">Без группы</option>
            <option v-for="group in referralGroups" :key="group.id" :value="String(group.id)">
              {{ group.name }}
            </option>
          </select>
          <div class="row">
            <button type="button" @click="createReferral">Создать</button>
            <button type="button" class="quiet" @click="closeReferralModal">Отмена</button>
          </div>
          <p v-if="referralError" class="error">{{ referralError }}</p>
        </div>
      </div>

      <div v-if="ledgerModalOpen" class="modal" aria-hidden="false">
        <div class="modal-backdrop" @click="closeLedgerModal" />
        <div class="modal-box modal-wide">
          <h2>Новая запись</h2>
          <label for="ledger-user">Клиент</label>
          <select id="ledger-user" v-model="ledgerForm.user_id">
            <option value="">Выберите клиента</option>
            <option v-for="item in ledgerUserOptions" :key="item.id" :value="String(item.id)">
              {{ person(item) }}
            </option>
          </select>
          <label for="ledger-kind">Тип</label>
          <select id="ledger-kind" v-model="ledgerForm.kind">
            <option v-for="opt in ledgerKindOptions" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </select>
          <div class="modal-grid">
            <div>
              <label for="ledger-usd">Сумма $</label>
              <input id="ledger-usd" v-model="ledgerForm.amount_usd" inputmode="decimal" placeholder="10">
            </div>
            <div>
              <label for="ledger-rub">Сумма ₽</label>
              <input id="ledger-rub" v-model="ledgerForm.amount_rub" inputmode="decimal" placeholder="0">
            </div>
          </div>
          <label for="ledger-date">Дата</label>
          <input id="ledger-date" v-model="ledgerForm.occurred_at" type="date">
          <label for="ledger-note">Пометка</label>
          <input id="ledger-note" v-model="ledgerForm.note" placeholder="Необязательно">
          <div class="row">
            <button type="button" @click="addLedgerEntry">Добавить</button>
            <button type="button" class="quiet" @click="closeLedgerModal">Отмена</button>
          </div>
          <p v-if="ledgerError" class="error">{{ ledgerError }}</p>
        </div>
      </div>

      <div v-if="creditModal.open" class="modal" aria-hidden="false">
        <div class="modal-backdrop" @click="closeCreditModal" />
        <div class="modal-box">
          <h2>Баланс</h2>
          <p v-if="creditModal.user" class="muted modal-sub">{{ person(creditModal.user) }} · {{ usd(creditModal.user.balance_usd) }}</p>
          <label for="credit-amount">Сумма $ (+ начислить / − списать)</label>
          <input
            id="credit-amount"
            v-model="creditModal.amount"
            inputmode="decimal"
            placeholder="+10 / −5"
            :disabled="creditModal.user && !!userCreditBusy[creditModal.user.id]"
            @keydown.enter.prevent="submitCreditModal"
          >
          <label for="credit-date">Дата</label>
          <input id="credit-date" v-model="creditModal.date" type="date">
          <div class="row">
            <button
              type="button"
              :disabled="creditModal.user && !!userCreditBusy[creditModal.user.id]"
              @click="submitCreditModal"
            >
              {{ creditModal.user && userCreditBusy[creditModal.user.id] ? 'Сохраняем…' : 'Применить' }}
            </button>
            <button type="button" class="quiet" @click="closeCreditModal">Отмена</button>
          </div>
          <p v-if="creditModal.error" class="error">{{ creditModal.error }}</p>
        </div>
      </div>

      <div v-if="financeModal" class="modal" aria-hidden="false">
        <div class="modal-backdrop" @click="closeFinanceModal" />
        <div class="modal-box modal-wide">
          <template v-if="financeModal === 'expense'">
            <h2>Новый расход</h2>
            <label>Счёт</label>
            <select v-model="financeExpenseForm.account_id">
              <option v-for="a in financeAccounts" :key="a.id" :value="String(a.id)">{{ a.name }}</option>
            </select>
            <label>Категория</label>
            <select v-model="financeExpenseForm.category_id">
              <option value="">Без категории</option>
              <option v-for="c in financeExpenseCategories" :key="c.id" :value="String(c.id)">{{ c.name }}</option>
            </select>
            <div class="modal-grid">
              <div>
                <label>Сумма ₽</label>
                <input v-model="financeExpenseForm.amount_rub" inputmode="decimal" placeholder="1000">
              </div>
              <div>
                <label>Дата</label>
                <input v-model="financeExpenseForm.occurred_at" type="date">
              </div>
            </div>
            <label>Комментарий</label>
            <input v-model="financeExpenseForm.note" placeholder="Пополнение поставщика / комиссия…">
            <div class="row">
              <button type="button" :disabled="financeSaving" @click="addFinanceExpense">Добавить</button>
              <button type="button" class="quiet" @click="closeFinanceModal">Отмена</button>
            </div>
          </template>

          <template v-else-if="financeModal === 'expense-edit' && financeEditExpense">
            <h2>Редактирование расхода #{{ financeEditExpense.id }}</h2>
            <label>Счёт</label>
            <select v-model="financeEditExpense.account_id">
              <option v-for="a in financeAccounts" :key="a.id" :value="String(a.id)">{{ a.name }}</option>
            </select>
            <label>Категория</label>
            <select v-model="financeEditExpense.category_id">
              <option value="">Без категории</option>
              <option v-for="c in financeExpenseCategories" :key="c.id" :value="String(c.id)">{{ c.name }}</option>
            </select>
            <div class="modal-grid">
              <div>
                <label>Сумма ₽</label>
                <input v-model="financeEditExpense.amount_rub" inputmode="decimal">
              </div>
              <div>
                <label>Дата</label>
                <input v-model="financeEditExpense.occurred_at" type="date">
              </div>
            </div>
            <label>Комментарий</label>
            <input v-model="financeEditExpense.note">
            <div class="row">
              <button type="button" :disabled="financeSaving" @click="saveFinanceExpenseEdit">Сохранить</button>
              <button type="button" class="quiet" @click="closeFinanceModal">Отмена</button>
            </div>
          </template>

          <template v-else-if="financeModal === 'withdrawal'">
            <h2>Новый вывод</h2>
            <label>Счёт</label>
            <select v-model="financeWithdrawalForm.account_id">
              <option v-for="a in financeAccounts" :key="a.id" :value="String(a.id)">{{ a.name }}</option>
            </select>
            <label>Категория</label>
            <select v-model="financeWithdrawalForm.category_id">
              <option value="">Без категории</option>
              <option v-for="c in financeWithdrawalCategories" :key="c.id" :value="String(c.id)">{{ c.name }}</option>
            </select>
            <div class="modal-grid">
              <div>
                <label>Сумма ₽</label>
                <input v-model="financeWithdrawalForm.amount_rub" inputmode="decimal">
              </div>
              <div>
                <label>Дата</label>
                <input v-model="financeWithdrawalForm.occurred_at" type="date">
              </div>
            </div>
            <label>Комментарий</label>
            <input v-model="financeWithdrawalForm.note">
            <div class="row">
              <button type="button" :disabled="financeSaving" @click="addFinanceWithdrawal">Добавить</button>
              <button type="button" class="quiet" @click="closeFinanceModal">Отмена</button>
            </div>
          </template>

          <template v-else-if="financeModal === 'account'">
            <h2>Новый счёт</h2>
            <label>Название</label>
            <input v-model="financeAccountForm.name" placeholder="ЮKassa / Тинькофф">
            <label>Провайдер</label>
            <select v-model="financeAccountForm.provider_key">
              <option value="">Обычный счёт</option>
              <option v-for="p in financeProviders" :key="p.value" :value="p.value">{{ p.label }}</option>
            </select>
            <label class="support-filter modal-check">
              <input v-model="financeAccountForm.is_default" type="checkbox">
              Дефолт для расходов
            </label>
            <label>Комментарий</label>
            <input v-model="financeAccountForm.note">
            <div class="row">
              <button type="button" :disabled="financeSaving" @click="addFinanceAccount">Создать</button>
              <button type="button" class="quiet" @click="closeFinanceModal">Отмена</button>
            </div>
          </template>

          <template v-else-if="financeModal === 'deposit'">
            <h2>Пополнение счёта</h2>
            <label>Счёт</label>
            <select v-model="financeDepositForm.account_id">
              <option v-for="a in financeAccounts" :key="a.id" :value="String(a.id)">{{ a.name }}</option>
            </select>
            <div class="modal-grid">
              <div>
                <label>Сумма ₽</label>
                <input v-model="financeDepositForm.amount_rub" inputmode="decimal" placeholder="1000">
              </div>
              <div>
                <label>Дата</label>
                <input v-model="financeDepositForm.occurred_at" type="date">
              </div>
            </div>
            <label>Комментарий</label>
            <input v-model="financeDepositForm.note">
            <div class="row">
              <button type="button" :disabled="financeSaving" @click="addFinanceDeposit">Пополнить</button>
              <button type="button" class="quiet" @click="closeFinanceModal">Отмена</button>
            </div>
          </template>

          <template v-else-if="financeModal === 'transfer'">
            <h2>Перевод между счетами</h2>
            <label>Откуда</label>
            <select v-model="financeTransferForm.account_id">
              <option disabled value="">Откуда</option>
              <option v-for="a in financeAccounts" :key="'f'+a.id" :value="String(a.id)">{{ a.name }}</option>
            </select>
            <label>Куда</label>
            <select v-model="financeTransferForm.counterparty_account_id">
              <option disabled value="">Куда</option>
              <option v-for="a in financeAccounts" :key="'t'+a.id" :value="String(a.id)">{{ a.name }}</option>
            </select>
            <div class="modal-grid">
              <div>
                <label>Сумма ₽</label>
                <input v-model="financeTransferForm.amount_rub" inputmode="decimal" placeholder="1000">
              </div>
              <div>
                <label>Дата</label>
                <input v-model="financeTransferForm.occurred_at" type="date">
              </div>
            </div>
            <label>Комментарий</label>
            <input v-model="financeTransferForm.note">
            <div class="row">
              <button type="button" :disabled="financeSaving" @click="addFinanceTransfer">Перевести</button>
              <button type="button" class="quiet" @click="closeFinanceModal">Отмена</button>
            </div>
          </template>

          <template v-else-if="financeModal === 'category'">
            <h2>Новая категория</h2>
            <label>Тип</label>
            <select v-model="financeCategoryForm.kind">
              <option value="expense">Расход</option>
              <option value="withdrawal">Вывод</option>
            </select>
            <label>Название</label>
            <input v-model="financeCategoryForm.name">
            <label>Цвет</label>
            <input v-model="financeCategoryForm.color" type="color">
            <div class="row">
              <button type="button" :disabled="financeSaving" @click="addFinanceCategory">Добавить</button>
              <button type="button" class="quiet" @click="closeFinanceModal">Отмена</button>
            </div>
          </template>

          <p v-if="financeError" class="error">{{ financeError }}</p>
        </div>
      </div>
    </main>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import AdminChart from '../components/AdminChart.vue'
import SupportShot from '../components/SupportShot.vue'
import AppIcon from '../components/ui/AppIcon.vue'
import { useAdminPanel } from '../composables/useAdminPanel'
import { useHead } from '../utils/useHead'

const userActionsId = ref(null)

function toggleUserActions(id) {
  userActionsId.value = userActionsId.value === id ? null : id
}

function runUserAction(fn) {
  userActionsId.value = null
  return fn()
}

function closeUserActions() {
  userActionsId.value = null
}

const {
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
  onLedgerSearchInput,
  setLedgerKindFilter,
  setLedgerUserFilter,
  openUserLedger,
  ledgerForm,
  ledgerError,
  ledgerUserOptions,
  ledgerKindOptions,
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
  userCreditBusy,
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
  copiedUserKeys,
  userKeyCopyBusy,
  copyUserKey,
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
  login,
  logout,
  setTab,
  setPeriod,
  saveSettings,
  ledgerModalOpen,
  openLedgerModal,
  closeLedgerModal,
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
  proxy,
} = useAdminPanel()

function onSupportPick(event) {
  addSupportFiles(event.target.files || [])
  event.target.value = ''
}

function onSupportPaste(event) {
  const items = event.clipboardData?.items || []
  const files = []
  for (const item of items) {
    if (item.type && item.type.startsWith('image/')) {
      const file = item.getAsFile()
      if (file) files.push(file)
    }
  }
  if (!files.length) return
  event.preventDefault()
  addSupportFiles(files)
}

onMounted(() => {
  useHead('Админка — Aimarket', true)
  document.addEventListener('click', closeUserActions)
})

onBeforeUnmount(() => {
  document.removeEventListener('click', closeUserActions)
})
</script>

<style scoped>
.admin-page {
  --bg: #f4f1ea;
  --surface: #fff;
  --surface-soft: #faf7f2;
  --border: #e4ddd2;
  --border-strong: #d9d0c3;
  --text: #1c1915;
  --muted: #6b645b;
  --accent: #1c1915;
  --danger: #8d2b2b;
  --danger-soft: #f8ecec;
  --ok: #2d6a4f;
  --ok-soft: #e8f3ed;
  --warn: #9a6700;
  --warn-soft: #faf3dd;
  --shadow: 0 10px 30px rgba(28, 25, 21, 0.06);
  --radius: 14px;
  --radius-sm: 10px;
  color-scheme: light;
  min-height: 100vh;
  background: var(--bg);
  color: var(--text);
  font: 15px/1.5 "Segoe UI", system-ui, sans-serif;
}
.admin-page *, .admin-page *::before, .admin-page *::after { box-sizing: border-box; }
.admin-page a { color: inherit; text-decoration: none; }
.admin-page a:hover { text-decoration: underline; }
.admin-page main { max-width: 1240px; margin: 0 auto; padding: 24px 20px 64px; }
.admin-page h1, .admin-page h2, .admin-page h3 { margin: 0; letter-spacing: -0.03em; }
.admin-page h1 { font-size: 28px; }
.admin-page h2 { font-size: 20px; }
.admin-page h3 { font-size: 15px; font-weight: 600; }
.admin-page .error { color: var(--danger); font-size: 13px; }
.admin-page .muted { color: var(--muted); font-size: 13px; }
.admin-page .ok-text { color: var(--ok); font-size: 13px; }
.admin-page code { font: 13px/1.45 ui-monospace, SFMono-Regular, Consolas, monospace; }

.admin-page .site-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin-bottom: 20px;
  flex-wrap: wrap;
}
.admin-page .site-head .links { display: flex; gap: 14px; align-items: center; flex-wrap: wrap; color: var(--muted); font-size: 13px; }
.admin-page .site-head .logout { margin-left: 4px; }
.admin-page .login-panel.boot { text-align: center; padding: 48px 24px; }
.admin-page .login-panel.boot h2 { margin-bottom: 8px; }

.admin-page .panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  padding: 22px 24px 24px;
}
.admin-page .panel + .panel, .admin-page .panel-head + .panel-body { margin-top: 16px; }
.admin-page .panel-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 18px;
}
.admin-page .panel-head h2 { margin: 0; }

.admin-page .login-panel { max-width: 420px; margin: 12vh auto 0; }

.admin-page label {
  display: block;
  margin: 14px 0 6px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.02em;
  text-transform: uppercase;
}
.admin-page label:first-child { margin-top: 0; }
.admin-page input, .admin-page select, .admin-page textarea {
  width: 100%;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  padding: 10px 12px;
  font: inherit;
  background: #fff;
  color: var(--text);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.admin-page input:focus, .admin-page select:focus, .admin-page textarea:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(28, 25, 21, 0.08);
}
.admin-page textarea { min-height: 88px; resize: vertical; }

.admin-page button {
  appearance: none;
  border: 0;
  border-radius: var(--radius-sm);
  padding: 9px 14px;
  font: inherit;
  font-weight: 600;
  cursor: pointer;
  background: var(--accent);
  color: #fff;
  transition: transform 0.12s ease, opacity 0.12s ease, background 0.12s ease;
}
.admin-page button:hover { transform: translateY(-1px); }
.admin-page button:active { transform: translateY(0); }
.admin-page button:disabled { opacity: 0.45; cursor: not-allowed; transform: none; }
.admin-page button.quiet { background: var(--surface-soft); color: var(--text); border: 1px solid var(--border); }
.admin-page button.danger { background: var(--danger); }
.admin-page button.sm { padding: 6px 10px; font-size: 13px; border-radius: 8px; }

.admin-page .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: 16px; }

.admin-page .tabs {
  display: flex;
  gap: 8px;
  flex-wrap: nowrap;
  overflow-x: auto;
  padding-bottom: 4px;
  margin-bottom: 18px;
  scrollbar-width: thin;
}
.admin-page .tabs button {
  background: var(--surface);
  color: var(--text);
  border: 1px solid var(--border);
  white-space: nowrap;
  flex: 0 0 auto;
}
.admin-page .tabs button.on {
  background: var(--accent);
  color: #fff;
  border-color: var(--accent);
}

.admin-page .periods { display: flex; gap: 8px; flex-wrap: wrap; }
.admin-page .periods button {
  background: var(--surface-soft);
  color: var(--text);
  border: 1px solid var(--border);
}
.admin-page .periods button.on { background: var(--accent); color: #fff; border-color: var(--accent); }

.admin-page .cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 12px;
}
.admin-page .card {
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 14px 16px;
  min-width: 0;
}
.admin-page .card span { display: block; color: var(--muted); font-size: 12px; margin-bottom: 6px; }
.admin-page .card b { display: block; font-size: 22px; letter-spacing: -0.03em; overflow-wrap: anywhere; }
.admin-page .card.bad { border-color: #e3b4b4; background: var(--danger-soft); }

.admin-page .block { margin-top: 24px; }
.admin-page .block:first-child { margin-top: 0; }
.admin-page .block > h2, .admin-page .block > h3 { margin-bottom: 12px; }

.admin-page .table-wrap {
  overflow: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: #fff;
}
.admin-page table { width: 100%; border-collapse: collapse; min-width: 520px; }
.admin-page th, .admin-page td {
  text-align: left;
  padding: 11px 14px;
  border-bottom: 1px solid #eee6dc;
  vertical-align: middle;
}
.admin-page th {
  background: var(--surface-soft);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.admin-page tbody tr:last-child td { border-bottom: 0; }
.admin-page tbody tr:hover td { background: rgba(250, 247, 242, 0.65); }
.admin-page td.num, .admin-page th.num { text-align: right; white-space: nowrap; }
.admin-page td.nowrap { white-space: nowrap; }
.admin-page td.actions, .admin-page th.actions {
  width: 1%;
  white-space: nowrap;
  text-align: right;
  vertical-align: middle;
}
.admin-page td.actions .actions-inner {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  justify-content: flex-end;
}
.admin-page .inline-form { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 14px; }
.admin-page .inline-form input, .admin-page .inline-form select { width: auto; min-width: 160px; flex: 1 1 160px; max-width: 280px; }
.admin-page .referral-toolbar { margin-bottom: 14px; flex-wrap: wrap; align-items: center; gap: 8px; }
.admin-page .referral-user-filter { margin-left: auto; flex: 0 0 auto; }
.admin-page .referral-owner { margin-left: 8px; }
.admin-page .tab-referrals td.referral-copy,
.admin-page .tab-referrals td.referral-delete,
.admin-page .tab-referrals td.referral-group { width: 1%; white-space: nowrap; text-align: center; vertical-align: middle; }
.admin-page .referral-copy-actions { display: inline-flex; gap: 4px; align-items: center; justify-content: center; }
.admin-page button.icon-btn {
  width: 30px;
  height: 30px;
  padding: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  line-height: 1;
}
.admin-page button.icon-btn svg { width: 15px; height: 15px; display: block; }
.admin-page button.icon-btn span { font-size: 13px; font-weight: 700; color: var(--accent); }
.admin-page .referral-system { margin-left: 8px; vertical-align: middle; }
.admin-page .tab-referrals td.referral-created { white-space: nowrap; vertical-align: middle; }
.admin-page .tab-referrals td.referral-group select { width: auto; min-width: 120px; max-width: 160px; padding: 6px 8px; font-size: 13px; }
.admin-page .tab-referrals td.num { white-space: nowrap; vertical-align: middle; }
.admin-page .tab-referrals td:first-child { vertical-align: middle; }
.admin-page tr.referral-group-row td { background: var(--surface-soft); font-weight: 600; cursor: pointer; }
.admin-page tr.referral-group-row:hover td { background: #f3eee6; }
.admin-page tr.referral-section-row td { background: #faf7f2; color: var(--muted); font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; }
.admin-page tr.referral-token-row td:first-child { padding-left: 28px; }
.admin-page .referral-toggle { display: inline-block; width: 16px; margin-right: 8px; color: var(--muted); }
.admin-page .referral-name { display: inline-flex; align-items: center; gap: 8px; }
.admin-page .referral-count { font-size: 11px; font-weight: 600; color: var(--muted); background: #fff; border: 1px solid var(--border); border-radius: 999px; padding: 2px 8px; }
.admin-page td select { width: 100%; min-width: 120px; max-width: 200px; padding: 6px 8px; font-size: 13px; }
.admin-page td.compact input { width: 72px; margin-right: 8px; }
.admin-page td .badge { margin-left: 8px; }
.admin-page .empty td { text-align: center; color: var(--muted); padding: 28px 14px; }

.admin-page .badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  text-transform: lowercase;
  border: 1px solid transparent;
}
.admin-page .badge.ok { background: var(--ok-soft); color: var(--ok); border-color: #c7e3d4; }
.admin-page .badge.warn { background: var(--warn-soft); color: var(--warn); border-color: #ecdca8; }
.admin-page .tab-emails .users-sub { margin: 0 0 14px; }
.admin-page .emails-table {
  min-width: 960px;
  width: 100%;
}
.admin-page .emails-table th,
.admin-page .emails-table td {
  padding: 10px 12px;
  vertical-align: top;
}
.admin-page .email-to {
  display: grid;
  gap: 2px;
}
.admin-page .email-error {
  max-width: 220px;
  font-size: 12px;
  color: var(--danger);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.admin-page .badge.neutral { background: var(--surface-soft); color: var(--muted); border-color: var(--border); }
.admin-page .badge.mail { background: #eef2f7; color: #3d4f66; border-color: #c9d4e3; }
.admin-page .badge.bad { background: var(--danger-soft); color: var(--danger); border-color: #e3b4b4; }

.admin-page .notice.bad {
  margin: 0 0 14px;
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  border: 1px solid #e3b4b4;
  font-size: 14px;
  line-height: 1.45;
}
.admin-page tr.row-alert td { background: #fff8f6; }
.admin-page .actions-cell { white-space: nowrap; text-align: right; }

.admin-page .settings-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
}
.admin-page .settings-block {
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 16px 18px 18px;
}
.admin-page .settings-block.wide { grid-column: 1 / -1; }
.admin-page .bonus-row {
  display: grid;
  grid-template-columns: auto minmax(90px, 140px) auto minmax(90px, 140px) auto;
  gap: 8px 10px;
  align-items: center;
  margin-bottom: 10px;
}
.admin-page .bonus-row label { margin: 0; }
.admin-page .bonus-row input { width: 100%; }
.admin-page .mail-hint { margin-top: 8px; }
.admin-page .mail-hint code { font-size: 12px; background: var(--surface-soft); padding: 1px 5px; border-radius: 4px; }
@media (max-width: 640px) {
  .admin-page .bonus-row { grid-template-columns: 1fr 1fr; }
  .admin-page .bonus-row button { grid-column: 1 / -1; }
}
.admin-page .stat-line {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 999px;
  background: var(--surface-soft);
  border: 1px solid var(--border);
  font-size: 13px;
  color: var(--muted);
}
.admin-page .stat-line strong { color: var(--text); }

.admin-page .tab-ledger .ledger-head {
  align-items: flex-start;
  margin-bottom: 20px;
}
.admin-page .ledger-sub { margin: 4px 0 0; }
.admin-page .ledger-checks {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
}
.admin-page .ledger-check {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding: 14px 14px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-soft);
}
.admin-page .ledger-check.ok {
  background: var(--ok-soft);
  border-color: #c7e3d4;
}
.admin-page .ledger-check.bad {
  background: var(--danger-soft);
  border-color: #e3b4b4;
}
.admin-page .ledger-check-label {
  color: var(--muted);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.02em;
  text-transform: uppercase;
}
.admin-page .ledger-check-value {
  font-size: 18px;
  font-weight: 650;
  letter-spacing: -0.03em;
  line-height: 1.25;
  overflow-wrap: anywhere;
}
.admin-page .ledger-check.ok .ledger-check-value { color: var(--ok); }
.admin-page .ledger-check.bad .ledger-check-value { color: var(--danger); }
.admin-page .balances-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.admin-page .balances-legend {
  margin-top: 14px;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-soft);
  font-size: 13px;
}
.admin-page .balances-legend summary { cursor: pointer; font-weight: 600; }
.admin-page .balances-legend ul { margin: 8px 0 0; padding-left: 18px; line-height: 1.55; }
.admin-page .balances-table td { vertical-align: top; }
.admin-page .balances-table .small { font-size: 12px; margin-top: 2px; }
.admin-page .balances-checks { min-width: 260px; max-width: 420px; }
.admin-page .check-line {
  font-size: 12.5px;
  line-height: 1.4;
  padding: 2px 0 2px 8px;
  border-left: 3px solid var(--border);
  margin-bottom: 4px;
}
.admin-page .check-line.warn { border-color: var(--warn); color: var(--warn); }
.admin-page .check-line.bad { border-color: var(--danger); color: var(--danger); }
.admin-page .diff-ok { color: var(--ok); font-weight: 600; }
.admin-page .diff-warn { color: var(--warn); font-weight: 600; }
.admin-page .diff-bad { color: var(--danger); font-weight: 600; }
.admin-page .link-btn {
  padding: 0;
  border: 0;
  background: none;
  color: var(--text);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
  text-align: left;
}
.admin-page .link-btn:hover { text-decoration: underline; }
.admin-page .ledger-check-hint {
  color: var(--muted);
  font-size: 12px;
}
.admin-page .ledger-create,
.admin-page .ledger-list {
  margin-top: 18px;
  padding: 16px 18px 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-soft);
}
.admin-page .ledger-create h3,
.admin-page .ledger-list-head h3 {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 650;
}
.admin-page .ledger-form {
  display: grid;
  grid-template-columns: minmax(160px, 1.5fr) minmax(110px, 0.9fr) repeat(2, minmax(90px, 0.8fr)) minmax(140px, 1.2fr) auto;
  gap: 10px;
  align-items: end;
}
.admin-page .ledger-form label { margin: 0 0 6px; }
.admin-page .ledger-form .field { min-width: 0; }
.admin-page .ledger-form .field.grow { min-width: 140px; }
.admin-page .ledger-add {
  height: 42px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  white-space: nowrap;
}
.admin-page .ledger-list { background: #fff; }
.admin-page .ledger-list-tools {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.admin-page .ledger-user-filter {
  margin: 0;
  min-width: min(220px, 100%);
}
.admin-page .ledger-user-filter select {
  height: 38px;
  padding: 0 12px;
  border-radius: 999px;
  font-size: 13px;
}
.admin-page .ledger-kind-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0 0 12px;
}
.admin-page .ledger-kind-filters button {
  height: 30px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: #fff;
  color: var(--muted-2);
  font: inherit;
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
}
.admin-page .ledger-kind-filters button.on {
  background: var(--ink);
  border-color: transparent;
  color: #fff;
}
.admin-page .ledger-kind-filters.compact button {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
}
.admin-page .user-ledger-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}
.admin-page .user-ledger-head h3 { margin: 0; }
.admin-page .user-ledger-tools {
  display: grid;
  gap: 8px;
  margin-bottom: 10px;
}
.admin-page .ledger-table .user-cell.linkish {
  width: 100%;
  border: 0;
  padding: 0;
  background: none;
  text-align: left;
  cursor: pointer;
  font: inherit;
  color: inherit;
}
.admin-page .ledger-table .user-cell.linkish:hover .user-name {
  text-decoration: underline;
}
.admin-page .ledger-list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.admin-page .ledger-list-head h3 { margin: 0; }
.admin-page .ledger-search {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0 12px;
  min-width: min(280px, 100%);
  height: 38px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--muted);
  text-transform: none;
  letter-spacing: 0;
  font-weight: 400;
}
.admin-page .ledger-search input {
  width: 100%;
  border: 0;
  padding: 0;
  background: transparent;
  box-shadow: none;
  font-size: 13px;
}
.admin-page .ledger-search input:focus {
  outline: none;
  box-shadow: none;
}
.admin-page .ledger-search:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(28, 25, 21, 0.08);
  background: #fff;
}
.admin-page .tab-ledger .table-wrap {
  border-color: var(--border);
  background: #fff;
}
.admin-page .ledger-table {
  width: 100%;
  min-width: 720px;
  border-collapse: collapse;
  table-layout: fixed;
}
.admin-page .ledger-table th:nth-child(1),
.admin-page .ledger-table td:nth-child(1) { width: 132px; }
.admin-page .ledger-table th:nth-child(2),
.admin-page .ledger-table td:nth-child(2) { width: 26%; }
.admin-page .ledger-table th:nth-child(3),
.admin-page .ledger-table td:nth-child(3) { width: auto; }
.admin-page .ledger-table th:nth-child(4),
.admin-page .ledger-table td:nth-child(4) { width: 110px; }
.admin-page .ledger-table th:nth-child(5),
.admin-page .ledger-table td:nth-child(5) {
  width: 48px;
  padding-left: 4px;
  padding-right: 12px;
}
.admin-page .ledger-table th,
.admin-page .ledger-table td {
  padding: 12px 14px;
  vertical-align: middle;
}
.admin-page .ledger-table td.num {
  text-align: right;
}
.admin-page .ledger-table td.actions {
  text-align: right;
  vertical-align: middle;
}
.admin-page .ledger-table .user-cell.compact {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.admin-page .ledger-table .user-cell.compact .user-channel {
  width: 24px;
  height: 24px;
  flex: 0 0 24px;
  border-radius: 7px;
  margin-top: 0;
}
.admin-page .ledger-table .user-name {
  font-weight: 500;
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.admin-page .ledger-op {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}
.admin-page .kind-badge {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 68px;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 650;
  border: 1px solid transparent;
  line-height: 1.2;
}
.admin-page .kind-badge.kind-topup {
  background: #eef4ff;
  color: #2f4f8c;
  border-color: #d5e0f5;
}
.admin-page .kind-badge.kind-credit {
  background: var(--surface-soft);
  color: var(--text);
  border-color: var(--border);
}
.admin-page .kind-badge.kind-spend {
  background: #f4f1ea;
  color: var(--muted);
  border-color: var(--border);
}
.admin-page .kind-badge.kind-adjust {
  background: var(--warn-soft);
  color: var(--warn);
  border-color: #ecdca8;
}
.admin-page .ledger-note {
  min-width: 0;
  color: var(--muted);
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.admin-page .ledger-amt {
  display: inline-flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  line-height: 1.25;
}
.admin-page .ledger-usd { font-weight: 600; }
.admin-page .ledger-rub {
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}
.admin-page .amt-in .ledger-usd { color: var(--ok); }
.admin-page .amt-out .ledger-usd { color: var(--muted); }
.admin-page .amt-zero .ledger-usd { color: var(--muted); font-weight: 500; }
.admin-page .amt-in { color: var(--ok); font-variant-numeric: tabular-nums; }
.admin-page .amt-out { color: var(--muted); font-variant-numeric: tabular-nums; }
.admin-page button.icon-btn.danger-ghost {
  background: transparent;
  color: var(--muted);
  border: 1px solid transparent;
}
.admin-page button.icon-btn.danger-ghost:hover {
  background: var(--danger-soft);
  color: var(--danger);
  border-color: #e3b4b4;
  transform: none;
}

.admin-page .tab-finance {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
}
.admin-page .tab-finance .finance-head {
  align-items: flex-start;
  margin-bottom: 18px;
}
.admin-page .finance-sub { margin: 4px 0 0; }
.admin-page .finance-kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}
.admin-page .finance-kpi {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding: 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-soft);
}
.admin-page .finance-kpi span {
  color: var(--muted);
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.02em;
}
.admin-page .finance-kpi b {
  font-size: 20px;
  letter-spacing: -0.03em;
  overflow-wrap: anywhere;
}
.admin-page .finance-kpi small {
  color: var(--muted);
  font-size: 12px;
}
.admin-page .finance-kpi.emphasis.ok {
  background: var(--ok-soft);
  border-color: #c7e3d4;
}
.admin-page .finance-kpi.emphasis.ok b { color: var(--ok); }
.admin-page .finance-kpi.emphasis.bad {
  background: var(--danger-soft);
  border-color: #e3b4b4;
}
.admin-page .finance-kpi.emphasis.bad b { color: var(--danger); }
.admin-page .finance-kpi.bad {
  background: var(--danger-soft);
  border-color: #e3b4b4;
}
.admin-page .finance-alert {
  margin: 0 0 14px;
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid #e3b4b4;
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 14px;
}
.admin-page .finance-alert b { color: var(--text); }
.admin-page .finance-grid {
  display: grid;
  grid-template-columns: 1.2fr 0.8fr;
  gap: 12px;
  margin-bottom: 16px;
}
.admin-page .finance-split {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-top: 18px;
}
.admin-page .finance-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.admin-page .finance-card-head h3 { margin: 0; }
.admin-page .finance-card-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
.admin-page .finance-card-head button.sm,
.admin-page .ledger-list-tools button.sm {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.admin-page .finance-form.stacked {
  grid-template-columns: 1fr;
}
.admin-page .cat-chip {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  color: #fff;
  font-size: 11px;
  font-weight: 650;
}
.admin-page .finance-edit {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}
.admin-page .finance-card {
  padding: 16px 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-soft);
}
.admin-page .finance-card.wide { grid-column: 1 / -1; }
.admin-page .finance-card h3 {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 650;
}
.admin-page .finance-breakdown {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 6px;
}
.admin-page .finance-breakdown li {
  display: grid;
  grid-template-columns: 18px 1fr auto;
  gap: 8px;
  align-items: baseline;
  font-size: 13px;
}
.admin-page .finance-breakdown .sign { color: var(--muted); }
.admin-page .finance-breakdown.emphasis,
.admin-page .finance-breakdown li.emphasis {
  margin-top: 4px;
  padding-top: 8px;
  border-top: 1px solid var(--border);
  font-weight: 650;
}
.admin-page .finance-breakdown li.ok b { color: var(--ok); }
.admin-page .finance-breakdown li.bad b { color: var(--danger); }
.admin-page .finance-hint { margin: 12px 0 0; }
.admin-page .finance-opening {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 10px;
}
.admin-page .finance-opening input {
  max-width: 180px;
}
.admin-page .finance-form {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr)) auto;
  gap: 10px;
  align-items: end;
}
.admin-page .finance-form .field { min-width: 0; }
.admin-page .finance-form .field.grow { grid-column: span 2; }
.admin-page .finance-form label { margin: 0 0 6px; }
.admin-page .finance-form button { height: 42px; }
.admin-page .finance-list {
  padding: 16px 18px 18px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: #fff;
}
.admin-page .finance-list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.admin-page .finance-list-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}
.admin-page .finance-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.admin-page .finance-filters button.on {
  background: var(--accent);
  color: #fff;
  border-color: var(--accent);
}
.admin-page .tab-finance .finance-card {
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
}
.admin-page .tab-finance .finance-card .table-wrap {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
}
.admin-page .finance-table {
  width: 100%;
  min-width: 0 !important;
  table-layout: fixed;
  border-collapse: collapse;
}
.admin-page .finance-table th,
.admin-page .finance-table td {
  padding: 10px 12px;
  vertical-align: middle;
  overflow: hidden;
  text-overflow: ellipsis;
}
.admin-page .finance-table input,
.admin-page .finance-table select {
  width: 100%;
  min-width: 0;
  max-width: 100%;
}

/* expenses / withdrawals / operations */
.admin-page .finance-ops-table th:nth-child(1),
.admin-page .finance-ops-table td:nth-child(1) { width: 104px; }
.admin-page .finance-ops-table th:nth-child(2),
.admin-page .finance-ops-table td:nth-child(2) { width: 16%; }
.admin-page .finance-ops-table th:nth-child(3),
.admin-page .finance-ops-table td:nth-child(3) { width: 20%; }
.admin-page .finance-ops-table th:nth-child(4),
.admin-page .finance-ops-table td:nth-child(4) { width: auto; }
.admin-page .finance-ops-table th:nth-child(5),
.admin-page .finance-ops-table td:nth-child(5) { width: 100px; }
.admin-page .finance-ops-table th:nth-child(6),
.admin-page .finance-ops-table td:nth-child(6) {
  width: 92px;
  padding-left: 4px;
  padding-right: 8px;
}
.admin-page .finance-ops-table.ops-log th:nth-child(2),
.admin-page .finance-ops-table.ops-log td:nth-child(2) { width: 110px; }
.admin-page .finance-ops-table.ops-log th:nth-child(6),
.admin-page .finance-ops-table.ops-log td:nth-child(6) {
  width: 100px;
  padding-left: 12px;
  padding-right: 12px;
}

/* accounts */
.admin-page .finance-accounts-table th:nth-child(1),
.admin-page .finance-accounts-table td:nth-child(1) { width: auto; }
.admin-page .finance-accounts-table th:nth-child(2),
.admin-page .finance-accounts-table td:nth-child(2) { width: 22%; }
.admin-page .finance-accounts-table th:nth-child(3),
.admin-page .finance-accounts-table td:nth-child(3) { width: 120px; }
.admin-page .finance-accounts-table th:nth-child(4),
.admin-page .finance-accounts-table td:nth-child(4) {
  width: 118px;
  padding-left: 4px;
  padding-right: 8px;
}
.admin-page .finance-accounts-table .account-name {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  flex-wrap: wrap;
}
.admin-page .finance-accounts-table .account-name b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

/* categories */
.admin-page .finance-cats-table th:nth-child(1),
.admin-page .finance-cats-table td:nth-child(1) { width: 96px; }
.admin-page .finance-cats-table th:nth-child(2),
.admin-page .finance-cats-table td:nth-child(2) { width: auto; }
.admin-page .finance-cats-table th:nth-child(3),
.admin-page .finance-cats-table td:nth-child(3) {
  width: 72px;
  text-align: center;
  overflow: visible;
}
.admin-page .finance-cats-table th:nth-child(4),
.admin-page .finance-cats-table td:nth-child(4) {
  width: 52px;
  padding-left: 4px;
  padding-right: 8px;
}
.admin-page .finance-cats-table .cat-name-input {
  width: 100%;
  min-width: 0;
  padding: 7px 10px;
  font-size: 13px;
}
.admin-page .finance-cats-table .cat-color-input {
  width: 40px;
  height: 32px;
  min-width: 40px;
  max-width: 40px;
  padding: 2px;
  border-radius: 8px;
  cursor: pointer;
}

.admin-page .finance-table td.num {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: visible;
}
.admin-page .finance-table td.actions {
  overflow: visible;
}
.admin-page .finance-table td.actions .actions-inner {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  justify-content: flex-end;
}
.admin-page .finance-table td.actions .quiet.sm {
  padding: 5px 8px;
  font-size: 12px;
}
.admin-page .finance-note-cell {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--muted);
  font-size: 13px;
}
.admin-page .finance-table .cat-chip {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.admin-page .kind-badge.fin-income {
  background: var(--ok-soft);
  color: var(--ok);
  border-color: #c7e3d4;
}
.admin-page .kind-badge.fin-expense {
  background: var(--danger-soft);
  color: var(--danger);
  border-color: #e3b4b4;
}
.admin-page .kind-badge.fin-reserve {
  background: var(--warn-soft);
  color: var(--warn);
  border-color: #ecdca8;
}
.admin-page .kind-badge.fin-release {
  background: #eef4ff;
  color: #2f4f8c;
  border-color: #d5e0f5;
}
.admin-page .kind-badge.fin-withdrawal {
  background: #f4f1ea;
  color: var(--text);
  border-color: var(--border);
}
.admin-page .kind-badge.fin-deposit {
  background: #e9f4fb;
  color: #2a6f97;
  border-color: #c9e0ef;
}
@media (max-width: 1100px) {
  .admin-page .finance-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .admin-page .finance-grid,
  .admin-page .finance-split { grid-template-columns: 1fr; }
  .admin-page .finance-form { grid-template-columns: 1fr 1fr; }
  .admin-page .finance-form .field.grow,
  .admin-page .finance-form button { grid-column: 1 / -1; }
}
@media (max-width: 640px) {
  .admin-page .finance-kpis { grid-template-columns: 1fr; }
  .admin-page .finance-form { grid-template-columns: 1fr; }
}

.admin-page .tab-users .users-head {
  align-items: flex-start;
  margin-bottom: 16px;
}
.admin-page .user-detail-head {
  gap: 16px;
}
.admin-page .user-detail-nav {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.admin-page .user-back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: fit-content;
}
.admin-page .user-detail-title {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
}
.admin-page .user-detail-title h2 {
  margin: 0;
  font-size: 1.35rem;
  line-height: 1.25;
}
.admin-page .user-channel.lg {
  width: 40px;
  height: 40px;
  flex-basis: 40px;
  border-radius: 12px;
  margin-top: 0;
}
.admin-page .user-detail-actions {
  justify-content: flex-end;
}
.admin-page .user-detail-boot {
  padding: 28px 0;
}
.admin-page .user-detail-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 0 0 18px;
}
.admin-page .user-kpi-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 18px;
}
.admin-page .user-kpi {
  display: grid;
  gap: 4px;
  padding: 14px 14px 12px;
  background:
    linear-gradient(165deg, #fffefb 0%, var(--surface-soft) 100%);
  border: 1px solid var(--border);
  border-radius: 14px;
  min-width: 0;
}
.admin-page .user-kpi span {
  font-size: 12px;
  color: var(--muted);
}
.admin-page .user-kpi b {
  font-size: 1.15rem;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}
.admin-page .user-kpi em {
  font-style: normal;
  font-size: 11px;
  color: var(--muted);
}
.admin-page .user-detail-grid {
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 16px;
  margin-bottom: 18px;
  align-items: start;
}
.admin-page .user-detail-grid > * {
  min-width: 0;
}
.admin-page .user-detail-grid > div > h3 {
  margin: 0 0 10px;
  font-size: 15px;
}
.admin-page .user-detail-grid-key {
  grid-template-columns: minmax(240px, 0.85fr) 1.15fr;
}
.admin-page .user-info-card,
.admin-page .user-key-panel {
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: var(--surface);
}
.admin-page .user-info-card h3,
.admin-page .user-key-panel h3 {
  margin: 0 0 12px;
}
.admin-page .user-key-card {
  display: grid;
  gap: 14px;
}
.admin-page .user-key-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.admin-page .user-key-copy {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
  font: inherit;
  color: inherit;
}
.admin-page .user-key-copy code {
  display: inline-block;
  max-width: min(280px, 70vw);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  color: var(--text);
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 6px 10px;
}
.admin-page .user-key-copy:hover code,
.admin-page .user-key-copy:focus-visible code {
  border-color: var(--border-strong);
  background: #fff;
}
.admin-page .user-key-copy.on code {
  color: var(--ok);
  background: var(--ok-soft);
  border-color: #c7e3d4;
}
.admin-page .user-key-meta {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin: 0;
}
.admin-page .user-key-meta > div {
  display: grid;
  gap: 2px;
  padding: 10px 12px;
  border-radius: 10px;
  background: var(--surface-soft);
  border: 1px solid var(--border);
}
.admin-page .user-key-meta dt {
  margin: 0;
  font-size: 11px;
  color: var(--muted);
}
.admin-page .user-key-meta dd {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.admin-page .user-key-empty {
  margin: 0;
  padding: 18px 0 6px;
}
.admin-page .user-detail-table-wrap {
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.admin-page .user-ledger-table-wrap {
  max-height: 420px;
  overflow: auto;
}
.admin-page .user-detail-table {
  min-width: 0;
  width: 100%;
  table-layout: fixed;
}
.admin-page .user-detail-table th,
.admin-page .user-detail-table td {
  padding: 9px 10px;
  font-size: 13px;
  vertical-align: middle;
}
.admin-page .user-detail-table th.date,
.admin-page .user-detail-table td.date {
  width: 118px;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.admin-page .user-detail-table td.id {
  width: 48px;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
.admin-page .user-detail-table td.model,
.admin-page .user-detail-table td.note {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.admin-page .user-detail-table .badge {
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}
.admin-page .user-dl {
  display: grid;
  gap: 8px;
  margin: 0;
}
.admin-page .user-dl > div {
  display: grid;
  grid-template-columns: 110px 1fr;
  gap: 8px;
  align-items: baseline;
}
.admin-page .user-dl dt {
  margin: 0;
  font-size: 12px;
  color: var(--muted);
}
.admin-page .user-dl dd {
  margin: 0;
  font-size: 13px;
  word-break: break-word;
}
.admin-page .mail-dl {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}
.admin-page .user-notify-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.admin-page .user-notify {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--surface-soft);
  font-size: 12px;
}
.admin-page .user-notify span { color: var(--muted); }
.admin-page .user-notify b { font-weight: 600; color: var(--muted); }
.admin-page .user-notify.on {
  background: var(--ok-soft);
  border-color: #c7e3d4;
}
.admin-page .user-notify.on b { color: var(--ok); }
.admin-page .user-open {
  display: block;
  width: 100%;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
  font: inherit;
  color: inherit;
}
.admin-page .user-open:hover .user-name {
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 2px;
}
.admin-page .user-support-feed {
  display: grid;
  gap: 8px;
  max-height: 420px;
  overflow: auto;
  padding-right: 4px;
}
.admin-page .user-support-msg {
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--surface-soft);
}
.admin-page .user-support-msg.staff {
  background: #f3f8f4;
  border-color: #d5e6db;
}
.admin-page .user-support-msg.user {
  background: #fff;
}
.admin-page .user-support-meta {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 4px;
  font-size: 12px;
}
.admin-page .user-support-msg p {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.45;
}
.admin-page .tiny { font-size: 11px; }
@media (max-width: 1100px) {
  .admin-page .user-kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .admin-page .user-detail-grid,
  .admin-page .user-detail-grid-key { grid-template-columns: 1fr; }
}
@media (max-width: 720px) {
  .admin-page .user-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .admin-page .user-notify-grid { grid-template-columns: 1fr; }
  .admin-page .user-dl > div { grid-template-columns: 1fr; gap: 2px; }
  .admin-page .user-key-meta { grid-template-columns: 1fr; }
  .admin-page .user-detail-table th.date,
  .admin-page .user-detail-table td.date { width: 102px; font-size: 12px; }
}
.admin-page .users-sub { margin: 4px 0 0; }
.admin-page .users-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.admin-page .users-search {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0 12px;
  min-width: min(280px, 100%);
  height: 38px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--muted);
  text-transform: none;
  letter-spacing: 0;
  font-weight: 400;
}
.admin-page .users-search input {
  width: 100%;
  border: 0;
  padding: 0;
  background: transparent;
  box-shadow: none;
  font-size: 13px;
}
.admin-page .users-search input:focus {
  outline: none;
  box-shadow: none;
}
.admin-page .users-search:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px rgba(28, 25, 21, 0.08);
  background: #fff;
}
.admin-page .users-table {
  min-width: 900px;
  table-layout: fixed;
  width: 100%;
}
.admin-page .users-table th,
.admin-page .users-table td {
  padding: 12px 14px;
  vertical-align: middle;
}
.admin-page .users-table th:nth-child(1),
.admin-page .users-table td:nth-child(1) { width: 32%; }
.admin-page .users-table th:nth-child(2),
.admin-page .users-table td:nth-child(2) { width: 96px; }
.admin-page .users-table th:nth-child(3),
.admin-page .users-table td:nth-child(3) { width: 140px; }
.admin-page .users-table th:nth-child(4),
.admin-page .users-table td:nth-child(4) { width: 110px; }
.admin-page .users-table th:nth-child(5),
.admin-page .users-table td:nth-child(5) { width: 100px; }
.admin-page .users-table th:nth-child(6),
.admin-page .users-table td:nth-child(6) {
  width: 128px;
  padding-left: 8px;
  padding-right: 12px;
  overflow: visible;
}
.admin-page .users-table-wrap { overflow: visible; }
.admin-page .tab-users .table-wrap.users-table-wrap { overflow-x: auto; overflow-y: visible; }
.admin-page .user-cell {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  min-width: 0;
}
.admin-page .user-channel {
  flex: 0 0 28px;
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  border: 1px solid var(--border);
  margin-top: 1px;
}
.admin-page .user-channel.tg {
  background: #e9f4fb;
  border-color: #c9e0ef;
  color: #2a6f97;
}
.admin-page .user-channel.web {
  background: #f3efe7;
  border-color: #ddd4c6;
  color: #6b645b;
}
.admin-page .user-meta {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.admin-page .user-name {
  font-weight: 550;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.admin-page .user-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}
.admin-page .user-badges .badge { margin: 0; }
.admin-page .tab-users tr.paid > td {
  background: #f3f8f4;
}
.admin-page .tab-users tr.paid:hover > td {
  background: #eaf3ed;
}
.admin-page .tab-users tr.blocked > td {
  opacity: 0.78;
}
.admin-page .tab-users td.balance {
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}
.admin-page .tab-users .key-copy {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: pointer;
  font: inherit;
  color: inherit;
}
.admin-page .tab-users .key-copy:disabled {
  cursor: wait;
  opacity: 0.7;
}
.admin-page .tab-users .key-copy code {
  display: inline-block;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 12px;
  color: var(--muted);
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 2px 6px;
  vertical-align: middle;
  transition: border-color 0.12s ease, color 0.12s ease, background 0.12s ease;
}
.admin-page .tab-users .key-copy:hover code,
.admin-page .tab-users .key-copy:focus-visible code {
  color: var(--text);
  border-color: var(--border-strong);
  background: #fff;
}
.admin-page .tab-users .key-copy.on code {
  color: var(--ok);
  background: var(--ok-soft);
  border-color: #c7e3d4;
}
.admin-page .tab-users .key-copy-hint {
  flex: 0 0 auto;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.02em;
  text-transform: uppercase;
  color: var(--muted);
}
.admin-page .tab-users .key-copy.on .key-copy-hint {
  color: var(--ok);
}
.admin-page .credit-open {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}
.admin-page .credit-open.busy,
.admin-page .credit-open:disabled {
  opacity: 0.7;
  cursor: wait;
}
.admin-page .credit-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid rgba(28, 25, 21, 0.2);
  border-top-color: var(--text);
  border-radius: 50%;
  display: block;
  animation: credit-spin 0.7s linear infinite;
}
@keyframes credit-spin {
  to { transform: rotate(360deg); }
}
.admin-page .access-status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--muted);
}
.admin-page .user-actions {
  position: relative;
  display: inline-flex;
  justify-content: flex-end;
  width: 100%;
}
.admin-page .user-actions-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}
.admin-page .user-actions-btn .icon {
  transition: transform 0.15s ease;
}
.admin-page .user-actions.open .user-actions-btn .icon {
  transform: rotate(180deg);
}
.admin-page .user-actions-menu {
  position: absolute;
  top: calc(100% + 4px);
  right: 0;
  z-index: 40;
  min-width: 196px;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: #fff;
  box-shadow: 0 12px 28px rgba(28, 25, 21, 0.14);
  display: grid;
  gap: 2px;
}
.admin-page .user-actions-menu button {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  margin: 0;
  padding: 9px 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text);
  font: inherit;
  font-size: 13px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
}
.admin-page .user-actions-menu button:hover {
  background: var(--surface-soft);
}
.admin-page .user-actions-menu button:disabled {
  opacity: 0.55;
  cursor: wait;
}
.admin-page .user-actions-menu button.danger {
  color: var(--danger);
}
.admin-page .user-actions-menu button.danger:hover {
  background: var(--danger-soft);
}
.admin-page .access-status::before {
  content: '';
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}
.admin-page .access-status.on { color: var(--ok); }
.admin-page .access-status.off { color: var(--danger); }
@media (max-width: 640px) {
  .admin-page .users-toolbar { width: 100%; }
  .admin-page .users-search { width: 100%; min-width: 0; }
}

.admin-page .kpi-group { margin-bottom: 18px; }
.admin-page .kpi-title {
  margin: 0 0 10px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.admin-page .charts {
  display: grid;
  grid-template-columns: 1fr;
  gap: 16px;
  margin: 8px 0 22px;
}
@media (min-width: 1100px) {
  .admin-page .charts { grid-template-columns: 1fr; }
}

.admin-page .chart-scroll { overflow-x: auto; margin-top: 4px; padding-bottom: 4px; }
.admin-page .chart, .admin-page .axis { display: flex; align-items: flex-end; gap: 4px; min-width: 100%; }
.admin-page .chart { height: 160px; padding-top: 8px; }
.admin-page .chart i {
  flex: 1 0 10px;
  background: linear-gradient(180deg, #3a342c 0%, var(--accent) 100%);
  border-radius: 6px 6px 0 0;
  min-height: 0;
  display: block;
}
.admin-page .chart i.empty { background: #e7e0d6; min-height: 4px; }
.admin-page .chart.alt i:not(.empty) { background: linear-gradient(180deg, #7a7267 0%, #5c564c 100%); }
.admin-page .axis { margin-top: 8px; }
.admin-page .axis b { flex: 1 0 10px; font-weight: 400; font-size: 11px; color: var(--muted); text-align: center; }

.admin-page .split { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; }

.admin-page .support-filter {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 6px 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface-soft);
  color: var(--text);
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0;
  text-transform: none;
  line-height: 1.2;
  cursor: pointer;
  user-select: none;
}
.admin-page .support-filter:hover {
  border-color: var(--border-strong);
  background: #fff;
}
.admin-page .support-filter input[type='checkbox'] {
  width: 16px;
  height: 16px;
  margin: 0;
  padding: 0;
  flex: 0 0 16px;
  border: 1px solid var(--border-strong);
  border-radius: 4px;
  accent-color: var(--accent);
  box-shadow: none;
  cursor: pointer;
}
.admin-page .support-filter .badge {
  margin: 0;
}
.admin-page .support-layout {
  display: grid;
  grid-template-columns: minmax(220px, 0.9fr) minmax(0, 1.4fr);
  gap: 14px;
  height: min(640px, calc(100vh - 210px));
  min-height: 420px;
  align-items: stretch;
}
.admin-page .support-list {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  overflow: auto;
  min-height: 0;
  height: 100%;
  background: var(--surface-soft);
}
.admin-page .support-item {
  width: 100%;
  display: grid;
  gap: 4px;
  padding: 12px;
  border: 0;
  border-radius: 0;
  border-bottom: 1px solid var(--border);
  background: transparent;
  color: var(--text);
  text-align: left;
  font: inherit;
  font-weight: 400;
  cursor: pointer;
  transform: none;
}
.admin-page .support-item:hover,
.admin-page .support-item:active {
  transform: none;
  background: #fff;
  color: var(--text);
}
.admin-page .support-item.on {
  background: #fff;
  color: var(--text);
  box-shadow: inset 3px 0 0 var(--accent);
}
.admin-page .support-item .muted { color: var(--muted); }
.admin-page .support-item-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.admin-page .support-item-top b {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.admin-page .empty-hint { padding: 18px 12px; margin: 0; }
.admin-page .support-chat-pane {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  background: #fff;
  overflow: hidden;
}
.admin-page .support-chat-head {
  flex-shrink: 0;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border);
  background: var(--surface-soft);
}
.admin-page .support-chat-head p { margin: 2px 0 0; }
.admin-page .admin-support-thread {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  background: var(--surface-soft);
}
.admin-page .support-bubble {
  max-width: 85%;
  padding: 8px 10px;
  border-radius: 12px;
  display: grid;
  gap: 3px;
}
.admin-page .support-bubble p {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 14px;
}
.admin-page .support-shots {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.admin-page .support-pending {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.admin-page .support-pending-item {
  position: relative;
  width: 64px;
  height: 64px;
}
.admin-page .support-pending-item img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  border-radius: 8px;
  border: 1px solid var(--border);
}
.admin-page .support-pending-item button {
  position: absolute;
  top: -6px;
  right: -6px;
  width: 18px;
  height: 18px;
  border: 0;
  border-radius: 50%;
  background: #1c1917;
  color: #fff;
  line-height: 18px;
  padding: 0;
  cursor: pointer;
}
.admin-page .support-attach {
  position: relative;
  display: inline-flex;
  align-items: center;
  height: 32px;
  padding: 0 12px;
  border: 1px solid var(--border);
  border-radius: 999px;
  font-size: 13px;
  cursor: pointer;
  background: #fff;
}
.admin-page .support-attach.off {
  opacity: 0.5;
  pointer-events: none;
}
.admin-page .support-attach input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
}
.admin-page .support-bubble time { font-size: 11px; color: var(--muted); }
.admin-page .support-bubble.user {
  align-self: flex-start;
  background: #fff;
  border: 1px solid var(--border);
}
.admin-page .support-bubble.staff {
  align-self: flex-end;
  background: var(--accent);
  color: #fff;
}
.admin-page .support-bubble.staff time { color: rgba(255, 255, 255, 0.7); }
.admin-page .support-composer {
  flex-shrink: 0;
  border-top: 1px solid var(--border);
  padding: 12px;
  display: grid;
  gap: 8px;
  background: #fff;
}
.admin-page .support-composer textarea {
  width: 100%;
  min-height: 72px;
  max-height: 160px;
  resize: vertical;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  padding: 10px 12px;
  font: inherit;
}
.admin-page .support-composer .row {
  margin-top: 0;
}
.admin-page .support-placeholder {
  margin: auto;
  padding: 24px;
  text-align: center;
}
@media (max-width: 900px) {
  .admin-page .panel-head {
    align-items: flex-start;
  }
  .admin-page .support-filter {
    width: 100%;
    justify-content: flex-start;
    border-radius: var(--radius-sm);
  }
  .admin-page .support-layout {
    grid-template-columns: 1fr;
    height: auto;
    min-height: 0;
    gap: 12px;
  }
  .admin-page .support-list {
    height: auto;
    max-height: 200px;
  }
  .admin-page .support-chat-pane {
    height: min(480px, calc(100dvh - 280px));
    min-height: 320px;
  }
  .admin-page .support-composer {
    padding: 10px;
  }
  .admin-page .support-composer textarea {
    min-height: 64px;
  }
  .admin-page .support-composer button {
    width: 100%;
  }
  .admin-page .support-bubble {
    max-width: 92%;
  }
}

.admin-page .modal {
  position: fixed;
  inset: 0;
  z-index: 30;
  display: grid;
  place-items: center;
  padding: 18px;
}
.admin-page .modal-backdrop {
  position: absolute;
  inset: 0;
  background: rgba(28, 25, 21, 0.45);
  backdrop-filter: blur(2px);
}
.admin-page .modal-box {
  position: relative;
  width: min(420px, 100%);
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 22px 22px 20px;
  box-shadow: 0 24px 60px rgba(28, 25, 21, 0.18);
  max-height: calc(100dvh - 36px);
  overflow: auto;
}
.admin-page .modal-box.modal-wide { width: min(480px, 100%); }
.admin-page .modal-box h2 { margin-bottom: 8px; }
.admin-page .modal-sub { margin: 0 0 14px; }
.admin-page .modal-box label {
  display: block;
  margin: 12px 0 6px;
  color: var(--muted);
  font-size: 13px;
}
.admin-page .modal-box label:first-of-type { margin-top: 0; }
.admin-page .modal-box .row { margin-top: 16px; }
.admin-page .modal-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.admin-page .modal-grid label { margin-top: 12px; }
.admin-page .modal-check {
  display: inline-flex !important;
  align-items: center;
  gap: 8px;
  margin-top: 14px !important;
  color: var(--text) !important;
  text-transform: none;
  width: auto;
}

@media (max-width: 1100px) {
  .admin-page .ledger-checks { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 960px) {
  .admin-page .settings-grid, .admin-page .split { grid-template-columns: 1fr; }
  .admin-page .ledger-form { grid-template-columns: 1fr 1fr; }
  .admin-page .ledger-add { grid-column: 1 / -1; width: 100%; }
}
@media (max-width: 640px) {
  .admin-page main { padding: 16px 14px 48px; }
  .admin-page .panel { padding: 18px 16px; }
  .admin-page .ledger-checks { grid-template-columns: 1fr 1fr; }
  .admin-page .ledger-form { grid-template-columns: 1fr; }
  .admin-page .ledger-search { width: 100%; min-width: 0; }
  .admin-page .ledger-create,
  .admin-page .ledger-list { padding: 14px; }
}

.admin-page .notice.ok {
  margin: 0 0 14px;
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  background: var(--ok-soft);
  color: var(--ok);
  border: 1px solid #c7e3d4;
  font-size: 14px;
}
.admin-page .tab-proxy h3 { margin: 0 0 10px; }
.admin-page .proxy-urls {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.admin-page .proxy-url {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: #fff;
}
.admin-page .proxy-url code { overflow-wrap: anywhere; }
.admin-page .proxy-url.on { background: var(--ok-soft); border-color: #c7e3d4; }
.admin-page .proxy-hint { margin: 12px 0 0; font-size: 13px; line-height: 1.5; }
.admin-page .proxy-hint code {
  background: #fff;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 12px;
  overflow-wrap: anywhere;
}
.admin-page .proxy-ssh-row { display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: 10px; }
.admin-page .proxy-code { min-height: 0; font: 12px/1.45 ui-monospace, SFMono-Regular, Consolas, monospace; }
.admin-page .proxy-deploy-row {
  display: flex;
  gap: 10px;
  align-items: flex-end;
  flex-wrap: wrap;
  margin-top: 4px;
}
.admin-page .proxy-deploy-row > div { flex: 1 1 280px; max-width: 420px; }
.admin-page .proxy-deploy-status {
  display: flex;
  gap: 10px;
  align-items: center;
  margin: 14px 0 10px;
  font-size: 13px;
}
.admin-page .proxy-log {
  margin: 10px 0 0;
  max-height: 340px;
  overflow: auto;
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  background: #1c1915;
  color: #ece7df;
  font: 12px/1.5 ui-monospace, SFMono-Regular, Consolas, monospace;
  white-space: pre-wrap;
  word-break: break-word;
}
.admin-page .proxy-check-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.admin-page .proxy-check-head h3 { margin: 0; }
.admin-page .proxy-checks { grid-template-columns: repeat(4, minmax(0, 1fr)); margin-top: 10px; }
.admin-page .ledger-check.warn { background: var(--warn-soft); border-color: #ecdca8; }
.admin-page .proxy-check-text { font-size: 13px; line-height: 1.4; overflow-wrap: anywhere; }
.admin-page .ledger-check.ok .proxy-check-text { color: var(--ok); }
.admin-page .ledger-check.bad .proxy-check-text { color: var(--danger); }
.admin-page .ledger-check.warn .proxy-check-text { color: var(--warn); }
.admin-page .proxy-config summary { cursor: pointer; font-weight: 600; }
.admin-page .proxy-config[open] summary { margin-bottom: 6px; }
@media (max-width: 900px) {
  .admin-page .proxy-urls,
  .admin-page .proxy-checks { grid-template-columns: minmax(0, 1fr); }
  .admin-page .settings-grid .settings-block { grid-column: 1 / -1; }
}
</style>
