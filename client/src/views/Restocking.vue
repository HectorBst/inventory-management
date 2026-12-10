<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <!-- Budget: slider and number field share one visible label and one state -->
    <div class="card budget-card">
      <label id="restocking-budget-label" for="restocking-budget-number" class="budget-label">
        {{ t('restocking.budgetLabel') }}
      </label>
      <div class="budget-controls">
        <div class="slider-group">
          <input
            type="range"
            class="budget-slider"
            min="0"
            :max="sliderMax"
            step="1"
            :value="sliderPosition"
            :aria-valuetext="usd(budget)"
            :disabled="controlsDisabled"
            :aria-label="t('restocking.budgetSliderLabel')"
            @input="onSliderInput"
          />
          <div class="budget-bounds" aria-hidden="true">
            <span>{{ usd(0) }}</span>
            <span>{{ maxBudget === null ? '' : usd(maxBudget) }}</span>
          </div>
        </div>
        <input
          id="restocking-budget-number"
          type="number"
          class="budget-number"
          inputmode="decimal"
          min="0"
          :max="maxBudget === null ? null : maxBudget"
          :step="budgetStep"
          :value="budgetText"
          :disabled="controlsDisabled"
          :aria-invalid="budgetInvalid ? 'true' : null"
          aria-describedby="restocking-budget-error"
          @input="onNumberInput"
          @change="onNumberCommit"
        />
      </div>
      <!-- Always rendered so the line keeps its height while a message appears and disappears -->
      <p id="restocking-budget-error" class="field-error" aria-live="polite">
        <template v-if="budgetInvalid">
          {{ t('restocking.budgetInvalid', { min: usd(0), max: usd(maxBudget || 0) }) }}
        </template>
      </p>
    </div>

    <div class="stats-grid restocking-stats">
      <div class="stat-card">
        <div class="stat-label">{{ t('restocking.stats.budget') }}</div>
        <div class="stat-value">{{ recommendation ? money(recommendation.budget) : '-' }}</div>
      </div>
      <div class="stat-card info">
        <div class="stat-label">{{ t('restocking.stats.plannedSpend') }}</div>
        <div class="stat-value">{{ recommendation ? money(recommendation.total_cost) : '-' }}</div>
      </div>
      <div class="stat-card success">
        <div class="stat-label">{{ t('restocking.stats.remaining') }}</div>
        <div class="stat-value">{{ recommendation ? money(recommendation.remaining_budget) : '-' }}</div>
      </div>
    </div>

    <section class="card" aria-labelledby="restocking-items-title">
      <div class="card-header">
        <!-- tabindex -1: focus lands here after Retry, when the button it was on disappears -->
        <h3 id="restocking-items-title" ref="itemsTitle" class="card-title" tabindex="-1">
          {{ t('restocking.recommendedItems') }}
        </h3>
      </div>

      <div v-if="showInitialLoading" class="loading" role="status">{{ t('restocking.loading') }}</div>

      <div v-else-if="loadError" class="error load-error" role="alert">
        <p>{{ t('restocking.loadError') }}</p>
        <button type="button" class="btn-secondary" @click="retry">{{ t('restocking.retry') }}</button>
      </div>

      <p v-else-if="recommendation.items.length === 0" class="empty-state">
        {{ t('restocking.empty') }}
      </p>

      <div
        v-else
        ref="scrollRegion"
        class="table-scroll"
        :class="{ refreshing: pending }"
        role="region"
        :aria-label="t('restocking.tableScrollLabel')"
        :aria-busy="pending ? 'true' : 'false'"
        :tabindex="tableOverflows ? 0 : null"
      >
        <table class="restocking-table">
          <caption class="sr-only">{{ t('restocking.tableCaption') }}</caption>
          <thead>
            <tr>
              <th scope="col">{{ t('restocking.table.sku') }}</th>
              <th scope="col">{{ t('restocking.table.item') }}</th>
              <th scope="col">{{ t('restocking.table.trend') }}</th>
              <th scope="col" class="num">{{ t('restocking.table.demand') }}</th>
              <th scope="col" class="num">{{ t('restocking.table.inStock') }}</th>
              <th scope="col" class="num">{{ t('restocking.table.quantity') }}</th>
              <th scope="col" class="num">{{ t('restocking.table.unitCost') }}</th>
              <th scope="col" class="num">{{ t('restocking.table.lineTotal') }}</th>
              <th scope="col" class="num">{{ t('restocking.table.leadTime') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="line in recommendation.items" :key="line.sku">
              <td><strong>{{ line.sku }}</strong></td>
              <td class="item-cell">{{ translateProductName(line.name) }}</td>
              <td>
                <span :class="['badge', line.trend]">{{ trendLabel(line.trend) }}</span>
              </td>
              <td class="num">{{ number(line.current_demand) }} -> {{ number(line.forecasted_demand) }}</td>
              <td class="num">{{ number(line.stock_on_hand) }}</td>
              <td class="num"><strong>{{ number(line.quantity) }}</strong></td>
              <td class="num">{{ money(line.unit_cost) }}</td>
              <td class="num">{{ money(line.line_total) }}</td>
              <td class="num">{{ number(line.lead_time_days) }}</td>
            </tr>
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" colspan="5">{{ t('restocking.footer.total') }}</th>
              <td class="num">{{ number(totalUnits) }}</td>
              <td></td>
              <td class="num">{{ money(recommendation.total_cost) }}</td>
              <td class="num">{{ number(longestLeadTime) }}</td>
            </tr>
            <tr>
              <th scope="row" colspan="8">{{ t('restocking.footer.estimatedDelivery') }}</th>
              <td class="num">{{ estimatedDelivery }}</td>
            </tr>
          </tfoot>
        </table>
      </div>

      <!-- Outcome of the last order attempt. Focus moves here so keyboard and screen reader users land on it. -->
      <div
        v-if="successOrder"
        ref="statusRegion"
        class="message success-message"
        role="status"
        tabindex="-1"
      >
        <p>{{ successText }}</p>
        <router-link to="/orders" class="message-link">{{ t('restocking.viewInOrders') }}</router-link>
      </div>
      <div
        v-if="submitError"
        ref="alertRegion"
        class="error submit-error"
        role="alert"
        tabindex="-1"
      >
        <!-- Same line on purpose: a line break between the two would drop the space the compiler keeps here -->
        <strong>{{ t('restocking.orderFailed') }}</strong> {{ submitErrorText }}
      </div>

      <div class="order-actions">
        <p v-if="orderHint" id="restocking-order-hint" class="order-hint">{{ orderHint }}</p>
        <button
          type="button"
          class="btn-primary place-order"
          :disabled="!canOrder"
          :aria-describedby="orderHint ? 'restocking-order-hint' : null"
          @click="placeOrder"
        >
          {{ submitting ? t('restocking.placingOrder') : t('restocking.placeOrder') }}
        </button>
      </div>
    </section>
  </div>
</template>

<script>
import { ref, computed, watch, nextTick, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'
import { formatDeliveryDate, addDaysUTC } from '../utils/date'

// Slider and spinner step, in USD
const BUDGET_STEP = 50
// Wait this long after the last gesture before calling the API, so dragging the
// slider does not fire one request per pixel.
const DEBOUNCE_MS = 250

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

    // Budget the user asked for (always a valid number) and the text shown in the number
    // field, which can hold half-typed input such as an empty string.
    const budget = ref(0)
    const budgetText = ref('0')
    const budgetInvalid = ref(false)

    // Last accepted API answer, and the budget it was computed for.
    const recommendation = ref(null)
    const loadedBudget = ref(null)
    // Slider upper bound. Stays null until the first answer, which keeps the controls disabled.
    const maxBudget = ref(null)

    const loadError = ref(false)
    // True from a budget gesture until the matching answer is on screen (debounce wait + request).
    const pending = ref(true)
    const submitting = ref(false)
    const successOrder = ref(null)
    // Why the last order attempt failed: 'refused' (HTTP 400) or 'generic' (anything else).
    // Only a key is kept, never the server's text, which is English and not translated.
    const submitError = ref(null)

    const statusRegion = ref(null)
    const alertRegion = ref(null)
    const itemsTitle = ref(null)
    const scrollRegion = ref(null)
    const tableOverflows = ref(false)

    let debounceTimer = null
    // Set when the page is left. An order request can outlive the page: its answer must then
    // neither start a new recommendation request nor touch the state of a component that is gone.
    let unmounted = false
    // Incremented on every gesture. An answer is only used if no newer gesture happened
    // since its request was scheduled; this drops stale answers when the budget changes fast.
    let requestSeq = 0

    const showInitialLoading = computed(() => recommendation.value === null && !loadError.value)
    const controlsDisabled = computed(() => maxBudget.value === null || submitting.value)

    // The slider works in whole positions (0 .. sliderMax), not in dollars. Position n is
    // min(n * BUDGET_STEP, maxBudget), so the last position is exactly maxBudget even when
    // maxBudget is not a multiple of the step, and a typed amount that is not a multiple
    // (such as 120) does not make the browser round the slider's own value.
    const sliderMax = computed(() => (maxBudget.value === null ? 0 : Math.ceil(maxBudget.value / BUDGET_STEP)))
    const sliderPosition = computed(() => {
      return Math.min(Math.max(Math.round(budget.value / BUDGET_STEP), 0), sliderMax.value)
    })

    const money = (amount) => formatCurrencyWithDecimals(amount, currentCurrency.value, 2)
    // The budget field is always entered in USD (the API's unit), whatever the display currency
    const usd = (amount) => formatCurrencyWithDecimals(amount, 'USD', 2)
    const number = (value) => value.toLocaleString(currentLocale.value === 'ja' ? 'ja-JP' : 'en-US')
    const daysText = (count) => t(count === 1 ? 'restocking.daysOne' : 'restocking.daysOther', { count })
    const trendLabel = (trend) => {
      return ['increasing', 'stable', 'decreasing'].includes(trend) ? t(`restocking.trend.${trend}`) : trend
    }

    const totalUnits = computed(() => {
      return recommendation.value ? recommendation.value.items.reduce((sum, line) => sum + line.quantity, 0) : 0
    })

    const longestLeadTime = computed(() => {
      return recommendation.value ? Math.max(0, ...recommendation.value.items.map(line => line.lead_time_days)) : 0
    })

    // Same rule as the server (today + longest lead time, on the UTC calendar) so the preview
    // matches the date the order will carry.
    const estimatedDelivery = computed(() => {
      return formatDeliveryDate(addDaysUTC(longestLeadTime.value), currentLocale.value) || '-'
    })

    const successText = computed(() => {
      const order = successOrder.value
      if (!order) return ''
      return t('restocking.orderSuccess', {
        orderNumber: order.order_number,
        date: formatDeliveryDate(order.expected_delivery, currentLocale.value) || order.expected_delivery,
        days: daysText(order.lead_time_days)
      })
    })

    const submitErrorText = computed(() => {
      if (submitError.value === 'refused') return t('restocking.orderRefused')
      return submitError.value ? t('restocking.orderFailedGeneric') : ''
    })

    // Place Order only acts on a recommendation that matches the budget on screen.
    const canOrder = computed(() => {
      return !submitting.value &&
        !pending.value &&
        !loadError.value &&
        !budgetInvalid.value &&
        recommendation.value !== null &&
        loadedBudget.value === budget.value &&
        recommendation.value.items.length > 0
    })

    // Visible reason next to the disabled button
    const orderHint = computed(() => {
      if (submitting.value || loadError.value || budgetInvalid.value) return ''
      if (pending.value) return t('restocking.hintUpdating')
      if (recommendation.value && recommendation.value.items.length === 0) return t('restocking.hintNoItems')
      return ''
    })

    const loadRecommendations = async (seq) => {
      const requested = budget.value
      loadError.value = false
      try {
        const data = await api.getRestockingRecommendations(requested)
        if (seq !== requestSeq) return
        recommendation.value = data
        maxBudget.value = data.max_budget
        loadedBudget.value = requested
      } catch (err) {
        if (seq !== requestSeq) return
        // Drop the old lines: showing them beside an error would suggest they are current.
        // The budget and slider bound stay as the user left them.
        recommendation.value = null
        loadError.value = true
        console.error('Failed to load restocking recommendations:', err)
      } finally {
        if (seq === requestSeq) pending.value = false
      }
    }

    const scheduleLoad = (immediate = false) => {
      clearTimeout(debounceTimer)
      const seq = ++requestSeq
      pending.value = true
      if (immediate) {
        loadRecommendations(seq)
      } else {
        debounceTimer = setTimeout(() => loadRecommendations(seq), DEBOUNCE_MS)
      }
    }

    const applyBudget = (value, immediate = false) => {
      const upper = maxBudget.value === null ? 0 : maxBudget.value
      // Whole cents, within [0, max]; the server would round anyway
      budget.value = Math.min(Math.max(Math.round(value * 100) / 100, 0), upper)
      scheduleLoad(immediate)
    }

    // A message about the last order (success or failure) describes the lines that were sent.
    // It goes away as soon as the user changes the budget. This is done in the handlers of the
    // user's gestures and not in scheduleLoad: after a successful order the page resets itself
    // to a budget of 0 through scheduleLoad, and must keep the success message it just showed.
    const clearOrderOutcome = () => {
      successOrder.value = null
      submitError.value = null
    }

    const onSliderInput = (event) => {
      clearOrderOutcome()
      budgetInvalid.value = false
      const upper = maxBudget.value === null ? 0 : maxBudget.value
      applyBudget(Math.min(Number(event.target.value) * BUDGET_STEP, upper))
      budgetText.value = String(budget.value)
    }

    const onNumberInput = (event) => {
      clearOrderOutcome()
      const raw = event.target.value
      budgetText.value = raw
      const value = Number(raw)
      if (raw.trim() === '' || !Number.isFinite(value) || value < 0) {
        // Half-typed or negative: keep the last valid recommendation and do not call the API
        budgetInvalid.value = true
        return
      }
      budgetInvalid.value = false
      applyBudget(value)
      // A value above the bound is clamped; show the amount that is really in use
      if (value > budget.value) budgetText.value = String(budget.value)
    }

    // On blur or Enter, put the field back in line with the budget in use
    const onNumberCommit = () => {
      budgetInvalid.value = false
      budgetText.value = String(budget.value)
    }

    // The Retry button disappears as soon as the reload starts; without this the focus would fall
    // back to <body>. The section title is a stable place to put it.
    const retry = async () => {
      scheduleLoad(true)
      await nextTick()
      if (itemsTitle.value) itemsTitle.value.focus()
    }

    const placeOrder = async () => {
      if (!canOrder.value) return
      submitting.value = true
      successOrder.value = null
      submitError.value = null
      try {
        // Only sku and quantity: the server recomputes prices and lead times
        const order = await api.createRestockingOrder({
          budget: loadedBudget.value,
          items: recommendation.value.items.map(line => ({ sku: line.sku, quantity: line.quantity }))
        })
        if (unmounted) return
        successOrder.value = order
        // Start over from a fresh recommendation so the same lines are not ordered twice by accident
        budgetText.value = '0'
        budgetInvalid.value = false
        applyBudget(0, true)
        await nextTick()
        if (statusRegion.value) statusRegion.value.focus()
      } catch (err) {
        const response = err.response || {}
        // The server's detail is for developers: log it, do not show it
        console.error('Failed to place restocking order:', response.data && response.data.detail, err)
        if (unmounted) return
        // Only our own translated texts reach the screen: the server's detail is English. A 400 is the
        // server refusing these lines; a 422, a 5xx or a network failure get the generic text.
        submitError.value = response.status === 400 ? 'refused' : 'generic'
        await nextTick()
        if (alertRegion.value) alertRegion.value.focus()
      } finally {
        if (!unmounted) submitting.value = false
      }
    }

    // The scroll region is only a tab stop when the table is wider than it (small screens),
    // so keyboard users do not meet a useless stop on wide screens.
    let resizeObserver = null
    const measureOverflow = () => {
      const el = scrollRegion.value
      tableOverflows.value = !!el && el.scrollWidth > el.clientWidth
    }

    if (typeof ResizeObserver === 'undefined') {
      tableOverflows.value = true
    } else {
      resizeObserver = new ResizeObserver(measureOverflow)
      watch(scrollRegion, (el) => {
        resizeObserver.disconnect()
        if (el) {
          resizeObserver.observe(el)
          if (el.firstElementChild) resizeObserver.observe(el.firstElementChild)
          measureOverflow()
        } else {
          tableOverflows.value = false
        }
      }, { flush: 'post' })
    }

    // First recommendation, at budget 0: it carries max_budget, which sizes the slider
    scheduleLoad(true)

    onBeforeUnmount(() => {
      unmounted = true
      clearTimeout(debounceTimer)
      requestSeq++
      if (resizeObserver) resizeObserver.disconnect()
    })

    return {
      t,
      budget,
      budgetText,
      budgetInvalid,
      budgetStep: BUDGET_STEP,
      maxBudget,
      sliderMax,
      sliderPosition,
      recommendation,
      loadError,
      pending,
      submitting,
      successOrder,
      submitError,
      submitErrorText,
      statusRegion,
      alertRegion,
      itemsTitle,
      scrollRegion,
      tableOverflows,
      showInitialLoading,
      controlsDisabled,
      canOrder,
      orderHint,
      totalUnits,
      longestLeadTime,
      estimatedDelivery,
      successText,
      money,
      usd,
      number,
      trendLabel,
      translateProductName,
      onSliderInput,
      onNumberInput,
      onNumberCommit,
      retry,
      placeOrder
    }
  }
}
</script>

<style scoped>
/* Budget control */
.budget-card {
  padding-bottom: 0.75rem;
}

.budget-label {
  display: block;
  font-size: 0.875rem;
  font-weight: 600;
  color: #0f172a;
  margin-bottom: 0.5rem;
}

.budget-controls {
  display: flex;
  align-items: flex-start;
  gap: 1.5rem;
}

.slider-group {
  flex: 1;
  min-width: 0;
}

.budget-slider {
  display: block;
  width: 100%;
  /* 44px tall hit area for touch; the visible track stays thin */
  height: 44px;
  margin: 0;
  accent-color: #2563eb;
  cursor: pointer;
}

.budget-slider:disabled {
  cursor: not-allowed;
}

.budget-bounds {
  display: flex;
  justify-content: space-between;
  font-size: 0.813rem;
  color: #64748b;
}

.budget-number {
  width: 10rem;
  min-height: 44px;
  padding: 0.5rem 0.75rem;
  /* #64748b on white is 4.8:1; WCAG 1.4.11 asks 3:1 for the edge of an input */
  border: 1px solid #64748b;
  border-radius: 6px;
  font-family: inherit;
  font-size: 0.938rem;
  color: #0f172a;
  background: white;
}

.budget-number:focus {
  outline: none;
  border-color: #3b82f6;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
}

.budget-number:focus-visible,
.budget-slider:focus-visible,
.btn-primary:focus-visible,
.btn-secondary:focus-visible,
.message:focus-visible,
.error:focus-visible,
.message-link:focus-visible,
.table-scroll:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.budget-number[aria-invalid='true'] {
  border-color: #dc2626;
}

.budget-number:disabled {
  background: #f1f5f9;
  color: #64748b;
  cursor: not-allowed;
}

.field-error {
  min-height: 1.25rem;
  margin-top: 0.5rem;
  font-size: 0.813rem;
  color: #991b1b;
}

/* The shared .stats-grid has a 280px column minimum, wider than a 320px screen */
.restocking-stats {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.restocking-stats .stat-value {
  font-size: 1.75rem;
}

/* Table */
.table-scroll {
  overflow-x: auto;
}

.table-scroll.refreshing {
  opacity: 0.6;
}

.restocking-table th,
.restocking-table td {
  white-space: nowrap;
}

.restocking-table .item-cell {
  white-space: normal;
  min-width: 12rem;
}

.restocking-table .num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.restocking-table tfoot th,
.restocking-table tfoot td {
  border-top: 1px solid #e2e8f0;
  background: #f8fafc;
  color: #0f172a;
  font-size: 0.875rem;
  font-weight: 600;
}

.restocking-table tfoot th {
  text-align: left;
  text-transform: none;
  letter-spacing: normal;
}

.restocking-table tfoot tr:hover {
  background: none;
}

.empty-state {
  padding: 2rem 1rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

/* Visually hidden, still read by screen readers (the table caption) */
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

/* Messages and actions */
.load-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.submit-error {
  margin: 1rem 0 0;
}

.message {
  margin-top: 1rem;
  padding: 1rem;
  border-radius: 8px;
  font-size: 0.938rem;
}

.success-message {
  background: #d1fae5;
  border: 1px solid #10b981;
  color: #065f46;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 1rem;
}

.message-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  color: #065f46;
  font-weight: 600;
  text-decoration: underline;
}

.order-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 0.75rem 1rem;
  margin-top: 1rem;
  padding-top: 1rem;
  border-top: 1px solid #e2e8f0;
}

.order-hint {
  font-size: 0.875rem;
  color: #64748b;
}

.btn-primary {
  min-height: 44px;
  padding: 0.625rem 1.5rem;
  background: #2563eb;
  color: white;
  border: none;
  border-radius: 8px;
  font-family: inherit;
  font-size: 0.938rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s ease;
}

.btn-primary:hover:not(:disabled) {
  background: #1e40af;
}

.btn-primary:disabled {
  background: #e2e8f0;
  color: #64748b;
  cursor: not-allowed;
}

.btn-secondary {
  min-height: 44px;
  padding: 0.5rem 1.25rem;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 500;
  color: #334155;
  cursor: pointer;
  transition: all 0.15s ease;
}

.btn-secondary:hover {
  background: #e2e8f0;
  border-color: #cbd5e1;
}

/* Small screens: figures in one column, controls stacked, full-width button */
@media (max-width: 800px) {
  .restocking-stats {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 640px) {
  .budget-controls {
    flex-direction: column;
    align-items: stretch;
    gap: 0.5rem;
  }

  .budget-number {
    width: 100%;
  }

  .order-actions {
    flex-direction: column;
    align-items: stretch;
  }

  .place-order {
    width: 100%;
  }
}
</style>
