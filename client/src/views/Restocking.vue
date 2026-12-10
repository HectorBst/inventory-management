<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="initializing" class="loading">{{ t('common.loading') }}</div>
    <!-- The slider cannot be drawn without max_budget, so a failed first load stops here -->
    <div v-else-if="maxBudget === null" class="error" role="alert">{{ t('restocking.loadError') }}</div>
    <template v-else>
      <div class="card budget-card">
        <div class="budget-heading">
          <label for="restocking-budget" class="budget-label">{{ t('restocking.budgetLabel') }}</label>
          <div class="budget-amount">{{ formattedBudget }}</div>
        </div>

        <!-- @input only fires on user interaction, so setting the budget programmatically on mount does not schedule a second request.
             Locked while an order is in flight: a slider move would clear the confirmation that the response then restores. -->
        <input
          id="restocking-budget"
          v-model.number="budget"
          type="range"
          class="budget-slider"
          min="0"
          :max="maxBudget"
          step="500"
          :aria-valuetext="formattedBudget"
          aria-describedby="restocking-budget-hint"
          :style="{ '--fill': `${fillPercent}%` }"
          :disabled="submitting"
          @input="onSliderInput"
        />
        <div class="budget-scale" aria-hidden="true">
          <span>{{ formatCurrency(0) }}</span>
          <span>{{ formatCurrency(maxBudget) }}</span>
        </div>
        <p id="restocking-budget-hint" class="budget-hint">{{ t('restocking.budgetHint') }}</p>

        <div v-if="loadFailed" class="error" role="alert">{{ t('restocking.loadError') }}</div>
        <!-- These figures come from the last applied response; they are dimmed while a newer one is pending -->
        <div v-else-if="recommendation" :class="['stats-grid', 'budget-stats', { updating: isUpdating }]">
          <div class="stat-card">
            <div class="stat-label">{{ t('restocking.budget') }}</div>
            <div class="stat-value">{{ formatCurrency(recommendation.budget) }}</div>
          </div>
          <div class="stat-card info">
            <div class="stat-label">{{ t('restocking.planCost') }}</div>
            <div class="stat-value">{{ formatCurrency(recommendation.total_cost) }}</div>
          </div>
          <div class="stat-card success">
            <div class="stat-label">{{ t('restocking.remaining') }}</div>
            <div class="stat-value">{{ formatCurrency(recommendation.remaining) }}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">{{ t('restocking.itemsToRestock') }}</div>
            <div class="stat-value">{{ items.length }}</div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header recommendations-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }}</h3>
          <button
            type="button"
            class="place-order-button"
            :disabled="!canPlaceOrder"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placingOrder') : t('restocking.placeOrder') }}
          </button>
        </div>

        <!-- Live regions stay in the DOM so screen readers announce the banner when it is inserted -->
        <div role="status">
          <div v-if="placedOrder" class="order-banner">
            <span>{{ orderPlacedMessage }}</span>
            <router-link to="/orders" class="order-banner-link">{{ t('restocking.viewOrders') }}</router-link>
          </div>
        </div>
        <div role="alert">
          <div v-if="orderErrorDetail" class="error">
            {{ t('restocking.orderError', { detail: orderErrorDetail }) }}
          </div>
        </div>

        <div v-if="!loadFailed && items.length === 0" class="empty-state">{{ t('restocking.noItems') }}</div>
        <div
          v-else-if="!loadFailed"
          :class="['table-container', { updating: isUpdating }]"
          :aria-busy="isUpdating ? 'true' : 'false'"
        >
          <table class="recommendations-table">
            <thead>
              <tr>
                <th scope="col">{{ t('restocking.table.sku') }}</th>
                <th scope="col">{{ t('restocking.table.itemName') }}</th>
                <th scope="col">{{ t('restocking.table.trend') }}</th>
                <th scope="col">{{ t('restocking.table.quantity') }} / {{ t('restocking.table.target') }}</th>
                <th scope="col" class="num">{{ t('restocking.table.unitCost') }}</th>
                <th scope="col" class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th scope="col" class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in items" :key="item.sku">
                <td><strong>{{ item.sku }}</strong></td>
                <td>{{ translateProductName(item.name) }}</td>
                <td>
                  <span :class="['badge', trendClass(item.trend)]">{{ trendLabel(item.trend) }}</span>
                </td>
                <td class="nowrap">
                  {{ item.quantity }} / {{ item.target_quantity }}
                  <!-- The greedy allocation can fund only part of an item's target -->
                  <span v-if="item.quantity < item.target_quantity" class="partial-tag">{{ t('restocking.partial') }}</span>
                </td>
                <td class="num">{{ formatUnitCost(item.unit_cost) }}</td>
                <td class="num"><strong>{{ formatCurrency(item.line_total) }}</strong></td>
                <td class="num">{{ t('restocking.days', { count: item.lead_time_days }) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>

<script>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { formatCurrency as formatCurrencyUtil, formatCurrencyWithDecimals } from '../utils/currency'

const BUDGET_STEP = 500
const DEBOUNCE_MS = 250
const KNOWN_TRENDS = ['increasing', 'stable', 'decreasing']

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName } = useI18n()

    // Slider position, in USD
    const budget = ref(0)
    // Upper bound of the slider, known after the first response (null until then)
    const maxBudget = ref(null)
    // Last applied API response: the table, the stats and the order payload all read from it
    const recommendation = ref(null)

    const initializing = ref(true)
    const loading = ref(false)
    const loadFailed = ref(false)
    // True between a slider move and the moment its debounced request is sent
    const pendingChange = ref(false)

    const submitting = ref(false)
    const placedOrder = ref(null)
    const orderErrorDetail = ref(null)

    // Plain variables: they drive no rendering
    let debounceTimer = null
    let requestSeq = 0

    const items = computed(() => recommendation.value?.items ?? [])

    const isUpdating = computed(() => loading.value || pendingChange.value)

    // Besides the required guards, ordering is also blocked during the debounce window and after
    // a failed load, so the order always matches the plan the slider currently describes.
    // Once an order is placed, the same plan cannot be ordered again until the slider moves,
    // which would otherwise submit an identical duplicate on a second click.
    const canPlaceOrder = computed(() => {
      return !!recommendation.value &&
        items.value.length > 0 &&
        !isUpdating.value &&
        !loadFailed.value &&
        !submitting.value &&
        !placedOrder.value
    })

    const formatCurrency = (amountUsd) => {
      return formatCurrencyUtil(Number(amountUsd) || 0, currentCurrency.value)
    }

    // Unit prices keep their cents (18.99 would otherwise read as 19)
    const formatUnitCost = (amountUsd) => {
      return formatCurrencyWithDecimals(Number(amountUsd) || 0, currentCurrency.value, 2)
    }

    const formatDate = (value) => {
      const date = new Date(value)
      if (isNaN(date.getTime())) return '-'
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      return date.toLocaleDateString(locale, { year: 'numeric', month: 'short', day: 'numeric' })
    }

    const formattedBudget = computed(() => formatCurrency(budget.value))

    const fillPercent = computed(() => {
      if (!maxBudget.value) return 0
      return Math.min(100, Math.max(0, (budget.value / maxBudget.value) * 100))
    })

    const trendKey = (trend) => String(trend || '').toLowerCase()

    const trendClass = (trend) => {
      const key = trendKey(trend)
      return KNOWN_TRENDS.includes(key) ? key : 'info'
    }

    const trendLabel = (trend) => {
      const key = trendKey(trend)
      return KNOWN_TRENDS.includes(key) ? t(`trends.${key}`) : trend
    }

    const orderPlacedMessage = computed(() => {
      if (!placedOrder.value) return ''
      return t('restocking.orderPlaced', {
        orderNumber: placedOrder.value.order_number,
        total: formatCurrency(placedOrder.value.total_value),
        date: formatDate(placedOrder.value.expected_delivery)
      })
    })

    // Each request gets a number; a response is applied only if no newer request was sent since,
    // so a slow response for an old slider position cannot overwrite a newer plan.
    // Returns the response when it was applied, null otherwise.
    const fetchRecommendations = async (value) => {
      const requestId = ++requestSeq
      loading.value = true
      try {
        const data = await api.getRestockingRecommendations(value)
        if (requestId !== requestSeq) return null
        // A previous error stays on screen until a response replaces it, so the empty state never flashes in between
        loadFailed.value = false
        recommendation.value = data
        maxBudget.value = data.max_budget
        return data
      } catch (err) {
        if (requestId !== requestSeq) return null
        console.error('Failed to load restocking recommendations:', err)
        // Drop the previous plan: it no longer matches the slider and must not be ordered
        recommendation.value = null
        loadFailed.value = true
        return null
      } finally {
        if (requestId === requestSeq) loading.value = false
      }
    }

    const onSliderInput = () => {
      placedOrder.value = null
      orderErrorDetail.value = null
      pendingChange.value = true
      clearTimeout(debounceTimer)
      debounceTimer = setTimeout(() => {
        debounceTimer = null
        pendingChange.value = false
        // Read the budget when the timer fires, not when the event fired
        fetchRecommendations(budget.value)
      }, DEBOUNCE_MS)
    }

    // Extract a readable message from FastAPI errors: 400 sends a string detail,
    // 422 sends a list of validation entries that each carry a msg
    const getErrorDetail = (err) => {
      const detail = err?.response?.data?.detail
      if (typeof detail === 'string' && detail.trim()) return detail
      if (Array.isArray(detail)) {
        const messages = detail.map(entry => entry?.msg).filter(Boolean)
        if (messages.length) return messages.join('; ')
      }
      return err?.message || t('common.error')
    }

    const placeOrder = async () => {
      // Also prevents a second submission while the first one is running
      if (!canPlaceOrder.value) return

      // Send the plan that is on screen (last applied response), not the slider's live value
      const plan = recommendation.value
      submitting.value = true
      placedOrder.value = null
      orderErrorDetail.value = null
      try {
        placedOrder.value = await api.createRestockingOrder({
          budget: plan.budget,
          items: plan.items.map(item => ({ sku: item.sku, quantity: item.quantity }))
        })
      } catch (err) {
        console.error('Failed to place restocking order:', err)
        orderErrorDetail.value = getErrorDetail(err)
      } finally {
        submitting.value = false
      }
    }

    onMounted(async () => {
      try {
        // First call with a zero budget only to learn max_budget
        const initial = await fetchRecommendations(0)
        if (!initial) return
        // Start at mid-range, snapped to the slider step
        const midBudget = Math.round(initial.max_budget / 2 / BUDGET_STEP) * BUDGET_STEP
        budget.value = midBudget
        if (midBudget !== initial.budget) {
          await fetchRecommendations(midBudget)
        }
      } finally {
        initializing.value = false
      }
    })

    onBeforeUnmount(() => {
      clearTimeout(debounceTimer)
      debounceTimer = null
      // Invalidate any request still in flight so its response is ignored
      requestSeq++
    })

    return {
      t,
      budget,
      maxBudget,
      recommendation,
      items,
      initializing,
      loadFailed,
      isUpdating,
      submitting,
      placedOrder,
      orderErrorDetail,
      canPlaceOrder,
      formattedBudget,
      fillPercent,
      orderPlacedMessage,
      formatCurrency,
      formatUnitCost,
      trendClass,
      trendLabel,
      translateProductName,
      onSliderInput,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card {
  padding: 1.5rem;
}

.budget-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  margin-bottom: 1rem;
}

.budget-label {
  color: #64748b;
  font-size: 0.875rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.budget-amount {
  font-size: 2.5rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.025em;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
}

/* Range input: native look removed, filled part drawn from --fill (WebKit) or ::-moz-range-progress (Firefox) */
.budget-slider {
  --fill: 0%;
  -webkit-appearance: none;
  appearance: none;
  display: block;
  width: 100%;
  height: 1.75rem;
  background: transparent;
  cursor: pointer;
  margin: 0;
}

.budget-slider:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.budget-slider:focus-visible {
  outline: none;
}

.budget-slider::-webkit-slider-runnable-track {
  height: 8px;
  border-radius: 999px;
  background: linear-gradient(
    to right,
    #3b82f6 0%,
    #3b82f6 var(--fill),
    #e2e8f0 var(--fill),
    #e2e8f0 100%
  );
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 22px;
  height: 22px;
  margin-top: -7px;
  border-radius: 50%;
  background: #ffffff;
  border: 2px solid #3b82f6;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.2);
  transition: box-shadow 0.15s ease, border-color 0.15s ease;
}

.budget-slider:hover::-webkit-slider-thumb {
  border-color: #2563eb;
}

.budget-slider:focus-visible::-webkit-slider-thumb {
  border-color: #2563eb;
  box-shadow: 0 0 0 4px rgba(59, 130, 246, 0.3);
}

.budget-slider::-moz-range-track {
  height: 8px;
  border-radius: 999px;
  background: #e2e8f0;
}

.budget-slider::-moz-range-progress {
  height: 8px;
  border-radius: 999px;
  background: #3b82f6;
}

.budget-slider::-moz-range-thumb {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #ffffff;
  border: 2px solid #3b82f6;
  box-shadow: 0 1px 3px rgba(15, 23, 42, 0.2);
  transition: box-shadow 0.15s ease, border-color 0.15s ease;
}

.budget-slider:hover::-moz-range-thumb {
  border-color: #2563eb;
}

.budget-slider:focus-visible::-moz-range-thumb {
  border-color: #2563eb;
  box-shadow: 0 0 0 4px rgba(59, 130, 246, 0.3);
}

.budget-scale {
  display: flex;
  justify-content: space-between;
  margin-top: 0.25rem;
  color: #64748b;
  font-size: 0.813rem;
  font-variant-numeric: tabular-nums;
}

.budget-hint {
  margin-top: 0.75rem;
  color: #64748b;
  font-size: 0.875rem;
  line-height: 1.5;
}

/* Narrower cards than the global grid so the four figures sit on one row inside the card */
.budget-stats {
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 1rem;
  margin: 1.25rem 0 0;
}

.budget-stats .stat-value {
  font-size: 1.75rem;
  font-variant-numeric: tabular-nums;
}

.updating {
  opacity: 0.6;
  transition: opacity 0.15s ease;
}

.recommendations-header {
  flex-wrap: wrap;
  gap: 0.75rem;
}

/* Same look as .po-button.create in Dashboard.vue */
.place-order-button {
  padding: 0.5rem 1rem;
  border: none;
  border-radius: 6px;
  font-size: 0.813rem;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
  background: #3b82f6;
  color: #ffffff;
}

.place-order-button:hover:not(:disabled) {
  background: #2563eb;
  transform: translateY(-1px);
  box-shadow: 0 2px 4px rgba(59, 130, 246, 0.3);
}

.place-order-button:focus-visible {
  outline: none;
  box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.35);
}

.place-order-button:disabled {
  background: #e2e8f0;
  color: #64748b;
  cursor: not-allowed;
}

.order-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem 1rem;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 1rem;
  border-radius: 8px;
  margin: 0 0 1rem;
  font-size: 0.938rem;
}

.order-banner-link {
  color: #065f46;
  font-weight: 600;
  text-decoration: underline;
  white-space: nowrap;
}

.order-banner-link:hover {
  color: #064e3b;
}

.empty-state {
  padding: 2rem 1rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

/* Keeps columns readable on small screens; .table-container scrolls horizontally instead */
.recommendations-table {
  min-width: 760px;
}

.num {
  text-align: right;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.nowrap {
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}

.partial-tag {
  display: inline-block;
  margin-left: 0.5rem;
  padding: 0.125rem 0.375rem;
  border-radius: 4px;
  background: #fef3c7;
  color: #92400e;
  font-size: 0.688rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.025em;
}

@media (max-width: 640px) {
  .budget-card {
    padding: 1.25rem;
  }

  .budget-amount {
    font-size: 2rem;
  }

  .budget-stats .stat-value {
    font-size: 1.5rem;
  }

  .place-order-button {
    width: 100%;
  }
}
</style>
