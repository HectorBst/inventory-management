<template>
  <div class="reports">
    <div class="page-header">
      <h2>{{ t('reports.title') }}</h2>
      <p>{{ t('reports.description') }}</p>
    </div>

    <div v-if="loading" class="loading" role="status">{{ t('reports.loading') }}</div>
    <div v-else-if="error" class="error" role="alert">{{ t('reports.loadError') }}</div>
    <div v-else-if="!hasData" class="card">
      <p class="empty-state">{{ t('reports.empty') }}</p>
    </div>
    <div v-else>
      <!-- Quarterly Performance -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.quarterly.title') }}</h3>
        </div>
        <div class="table-container">
          <table class="reports-table">
            <thead>
              <tr>
                <th>{{ t('reports.quarterly.quarter') }}</th>
                <th>{{ t('orders.totalOrders') }}</th>
                <th>{{ t('orders.totalRevenue') }}</th>
                <th>{{ t('orders.avgOrderValue') }}</th>
                <th>{{ t('reports.quarterly.fulfillmentRate') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="q in quarterlyData" :key="q.quarter">
                <td>
                  <strong>{{ formatQuarter(q.quarter) }}</strong>
                </td>
                <td>{{ q.total_orders }}</td>
                <td>{{ formatMoney(q.total_revenue) }}</td>
                <td>{{ formatMoney(q.avg_order_value) }}</td>
                <td>
                  <span :class="getFulfillmentClass(q.fulfillment_rate)">
                    {{ formatPercent(q.fulfillment_rate) }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Monthly Trends Chart -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.trend.title') }}</h3>
        </div>
        <div class="chart-container">
          <div class="bar-chart">
            <div v-for="row in monthlyRows" :key="row.key" class="bar-wrapper">
              <div class="bar-container">
                <div class="bar" :style="{ height: row.barHeight + 'px' }" :title="row.revenueText"></div>
              </div>
              <div class="bar-label">{{ row.label }}</div>
            </div>
          </div>
        </div>
      </div>

      <!-- Month-over-Month Comparison -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.momAnalysis.title') }}</h3>
        </div>
        <div class="table-container">
          <table class="reports-table">
            <thead>
              <tr>
                <th>{{ t('reports.momAnalysis.month') }}</th>
                <th>{{ t('reports.momAnalysis.orders') }}</th>
                <th>{{ t('reports.momAnalysis.revenue') }}</th>
                <th>{{ t('reports.momAnalysis.change') }}</th>
                <th>{{ t('reports.momAnalysis.growthRate') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in monthlyRows" :key="row.key">
                <td>
                  <strong>{{ row.label }}</strong>
                </td>
                <td>{{ row.orders }}</td>
                <td>{{ row.revenueText }}</td>
                <td>
                  <span v-if="row.comparable" :class="row.changeClass">{{ row.changeText }}</span>
                  <span v-else>-</span>
                </td>
                <td>
                  <span v-if="row.comparable" :class="row.changeClass">{{ row.growthText }}</span>
                  <span v-else>-</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Summary Stats -->
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.stats.totalRevenue') }}</div>
          <div class="stat-value">{{ formatMoney(totalRevenue) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.stats.avgMonthlyRevenue') }}</div>
          <div class="stat-value">{{ formatMoney(avgMonthlyRevenue) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.stats.totalOrders') }}</div>
          <div class="stat-value">{{ totalOrders }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.stats.bestQuarter') }}</div>
          <div class="stat-value">{{ bestQuarter }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'

// Height in px of the tallest bar of the revenue chart
const MAX_BAR_HEIGHT = 200

// months.* translation keys, in calendar order
const MONTH_KEYS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']

// Missing or non-numeric values count as 0 in sums and comparisons
const toNumber = (value) => {
  const number = Number(value)
  return Number.isFinite(number) ? number : 0
}

// True when the value is a usable amount: a finite number or a numeric string.
// null, undefined, an empty string and text are missing amounts (unlike toNumber, which counts them as 0).
const hasAmount = (value) => {
  if (typeof value === 'number') return Number.isFinite(value)
  return typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value))
}

// "2025-03" -> { year: 2025, month: 3 }, null when the value is not a valid YYYY-MM
const parseMonth = (value) => {
  const match = /^(\d{4})-(0[1-9]|1[0-2])$/.exec(value ?? '')
  return match ? { year: Number(match[1]), month: Number(match[2]) } : null
}

// True when `current` is the calendar month right after `previous`.
// The API omits months without orders, so the previous row is not always the previous month.
const isNextMonth = (previous, current) => {
  const from = parseMonth(previous)
  const to = parseMonth(current)
  if (!from || !to) return false
  return to.year * 12 + to.month - (from.year * 12 + from.month) === 1
}

export default {
  name: 'Reports',
  setup() {
    const { t, currentCurrency } = useI18n()

    // Use shared filters (global filter bar)
    const { selectedPeriod, selectedLocation, selectedCategory, selectedStatus, getCurrentFilters } = useFilters()

    const loading = ref(true)
    const error = ref(false)
    const quarterlyData = ref([])
    const monthlyData = ref([])

    // Each load gets a number; only the latest one may write its result.
    // Without it, a slow response to an old filter could overwrite a newer one.
    let latestRequest = 0

    const loadReports = async () => {
      const request = ++latestRequest
      loading.value = true
      error.value = false
      try {
        const filters = getCurrentFilters()
        const [quarterly, monthly] = await Promise.all([
          api.getQuarterlyReports(filters),
          api.getMonthlyTrends(filters)
        ])
        if (request !== latestRequest) return
        quarterlyData.value = quarterly
        monthlyData.value = monthly
      } catch (err) {
        console.error('Failed to load reports:', err)
        if (request !== latestRequest) return
        error.value = true
      } finally {
        if (request === latestRequest) loading.value = false
      }
    }

    // Watch for filter changes and reload data
    watch([selectedPeriod, selectedLocation, selectedCategory, selectedStatus], () => {
      loadReports()
    })

    onMounted(loadReports)

    // Amounts come from the API in USD; the shared utility converts to JPY in Japanese.
    // The utility throws on null, so a missing amount is shown as "-".
    const formatMoney = (amount) => {
      const value = amount === null || amount === undefined ? NaN : Number(amount)
      return Number.isFinite(value) ? formatCurrencyWithDecimals(value, currentCurrency.value, 2) : '-'
    }

    const formatPercent = (value) => (value === null || value === undefined ? '-' : `${value}%`)

    // "Q1-2025" -> "Q1-2025" (en) / "2025年第1四半期" (ja)
    const formatQuarter = (quarter) => {
      const match = /^Q([1-4])-(\d{4})$/.exec(quarter ?? '')
      return match ? t('reports.quarterLabel', { quarter: match[1], year: match[2] }) : String(quarter ?? '-')
    }

    // "2025-03" -> "Mar 2025" (en) / "2025年3月" (ja)
    const formatMonth = (value) => {
      const parsed = parseMonth(value)
      if (!parsed) return String(value ?? '-')
      return t('reports.monthLabel', { month: t(`months.${MONTH_KEYS[parsed.month - 1]}`), year: parsed.year })
    }

    const getFulfillmentClass = (rate) => {
      if (rate === null || rate === undefined) return 'badge'
      if (rate >= 90) return 'badge success'
      if (rate >= 75) return 'badge warning'
      return 'badge danger'
    }

    // Both lists come from the same orders: nothing to show when a filter matches none
    const hasData = computed(() => quarterlyData.value.length > 0 || monthlyData.value.length > 0)

    // One row per month, with everything the chart and the month-over-month table display.
    // The maximum revenue is found once per data change, not once per bar.
    const monthlyRows = computed(() => {
      const months = monthlyData.value
      const maxRevenue = months.reduce((max, month) => Math.max(max, toNumber(month.revenue)), 0)

      return months.map((month, index) => {
        const revenue = toNumber(month.revenue)
        const previous = index > 0 ? months[index - 1] : null
        const row = {
          key: month.month,
          label: formatMonth(month.month),
          orders: month.order_count,
          revenueText: formatMoney(month.revenue),
          barHeight: maxRevenue > 0 ? (revenue / maxRevenue) * MAX_BAR_HEIGHT : 0,
          comparable: previous !== null && isNextMonth(previous.month, month.month),
          changeClass: '',
          changeText: '',
          growthText: ''
        }

        if (row.comparable && (!hasAmount(month.revenue) || !hasAmount(previous.revenue))) {
          // One of the two months has no revenue figure: comparing against an assumed 0 would show
          // an invented change ("+$X", "-100%"), so both cells show "-" like any missing amount.
          row.changeText = '-'
          row.growthText = '-'
        } else if (row.comparable) {
          const previousRevenue = toNumber(previous.revenue)
          const change = revenue - previousRevenue
          if (change > 0) {
            row.changeClass = 'positive-change'
            row.changeText = `+${formatMoney(change)}`
          } else if (change < 0) {
            row.changeClass = 'negative-change'
            row.changeText = `-${formatMoney(Math.abs(change))}`
          } else {
            row.changeText = formatMoney(0)
          }

          if (previousRevenue === 0) {
            row.growthText = t('reports.notAvailable')
          } else {
            const rate = (change / previousRevenue) * 100
            row.growthText = `${rate > 0 ? '+' : ''}${rate.toFixed(1)}%`
          }
        }

        return row
      })
    })

    // Summary stats, derived from the loaded data
    const totalRevenue = computed(() => monthlyData.value.reduce((sum, month) => sum + toNumber(month.revenue), 0))

    const avgMonthlyRevenue = computed(() => {
      return monthlyData.value.length > 0 ? totalRevenue.value / monthlyData.value.length : 0
    })

    const totalOrders = computed(() => monthlyData.value.reduce((sum, month) => sum + toNumber(month.order_count), 0))

    const bestQuarter = computed(() => {
      let best = null
      for (const quarter of quarterlyData.value) {
        if (best === null || toNumber(quarter.total_revenue) > toNumber(best.total_revenue)) best = quarter
      }
      return best ? formatQuarter(best.quarter) : '-'
    })

    return {
      t,
      loading,
      error,
      hasData,
      quarterlyData,
      monthlyRows,
      totalRevenue,
      avgMonthlyRevenue,
      totalOrders,
      bestQuarter,
      formatMoney,
      formatPercent,
      formatQuarter,
      getFulfillmentClass
    }
  }
}
</script>

<style scoped>
.card {
  background: white;
  border-radius: 12px;
  padding: 1.5rem;
  margin-bottom: 1.5rem;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
}

.card-header {
  margin-bottom: 1.5rem;
}

.card-title {
  font-size: 1.25rem;
  font-weight: 600;
  color: #0f172a;
  margin: 0;
}

.reports-table {
  width: 100%;
  border-collapse: collapse;
}

.reports-table th {
  background: #f8fafc;
  padding: 0.75rem;
  text-align: left;
  font-weight: 600;
  color: #64748b;
  border-bottom: 2px solid #e2e8f0;
}

.reports-table td {
  padding: 0.75rem;
  border-bottom: 1px solid #e2e8f0;
}

.empty-state {
  padding: 3rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

.chart-container {
  padding: 2rem 1rem;
  min-height: 300px;
}

.bar-chart {
  display: flex;
  align-items: flex-end;
  justify-content: space-around;
  height: 250px;
  gap: 0.5rem;
}

.bar-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
  flex: 1;
  max-width: 80px;
}

.bar-container {
  height: 200px;
  display: flex;
  align-items: flex-end;
  width: 100%;
}

.bar {
  width: 100%;
  background: linear-gradient(to top, #3b82f6, #60a5fa);
  border-radius: 4px 4px 0 0;
  transition: all 0.3s;
  cursor: pointer;
}

.bar:hover {
  background: linear-gradient(to top, #2563eb, #3b82f6);
}

.bar-label {
  font-size: 0.75rem;
  color: #64748b;
  text-align: center;
  transform: rotate(-45deg);
  white-space: nowrap;
  margin-top: 1.5rem;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
  gap: 1rem;
  margin-top: 1.5rem;
}

.stat-card {
  background: white;
  border-radius: 12px;
  padding: 1.5rem;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  border-left: 4px solid #3b82f6;
}

.stat-label {
  font-size: 0.875rem;
  color: #64748b;
  margin-bottom: 0.5rem;
}

.stat-value {
  font-size: 1.875rem;
  font-weight: 700;
  color: #0f172a;
}

.badge {
  padding: 0.25rem 0.75rem;
  border-radius: 9999px;
  font-size: 0.875rem;
  font-weight: 500;
}

.badge.success {
  background: #dcfce7;
  color: #166534;
}

.badge.warning {
  background: #fef3c7;
  color: #92400e;
}

.badge.danger {
  background: #fee2e2;
  color: #991b1b;
}

.positive-change {
  color: #16a34a;
  font-weight: 600;
}

.negative-change {
  color: #dc2626;
  font-weight: 600;
}

.error {
  background: #fee2e2;
  color: #991b1b;
  padding: 1rem;
  border-radius: 8px;
  margin: 1rem 0;
}
</style>
