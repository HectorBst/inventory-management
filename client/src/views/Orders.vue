<template>
  <div class="orders">
    <div class="page-header">
      <h2>{{ t('orders.title') }}</h2>
      <p>{{ t('orders.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="stats-grid">
        <div class="stat-card success">
          <div class="stat-label">{{ t('status.delivered') }}</div>
          <div class="stat-value">{{ getOrdersByStatus('Delivered').length }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('status.shipped') }}</div>
          <div class="stat-value">{{ getOrdersByStatus('Shipped').length }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('status.processing') }}</div>
          <div class="stat-value">{{ getOrdersByStatus('Processing').length }}</div>
        </div>
        <div class="stat-card danger">
          <div class="stat-label">{{ t('status.backordered') }}</div>
          <div class="stat-value">{{ getOrdersByStatus('Backordered').length }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('orders.allOrders') }} ({{ orders.length }})</h3>
        </div>
        <div class="table-container">
          <table class="orders-table">
            <thead>
              <tr>
                <th class="col-order-number">{{ t('orders.table.orderNumber') }}</th>
                <th class="col-customer">{{ t('orders.table.customer') }}</th>
                <th class="col-items">{{ t('orders.table.items') }}</th>
                <th class="col-status">{{ t('orders.table.status') }}</th>
                <th class="col-date">{{ t('orders.table.orderDate') }}</th>
                <th class="col-date">{{ t('orders.table.expectedDelivery') }}</th>
                <th class="col-value">{{ t('orders.table.totalValue') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="order in orders" :key="order.id">
                <td class="col-order-number"><strong>{{ order.order_number }}</strong></td>
                <td class="col-customer">{{ translateCustomerName(order.customer) }}</td>
                <td class="col-items">
                  <details class="items-details">
                    <summary class="items-summary">
                      {{ t('orders.itemsCount', { count: order.items.length }) }}
                    </summary>
                    <div class="items-dropdown">
                      <div v-for="(item, idx) in order.items" :key="idx" class="item-entry">
                        <span class="item-name">{{ translateProductName(item.name) }}</span>
                        <span class="item-meta">{{ t('orders.quantity') }}: {{ item.quantity }} @ {{ currencySymbol }}{{ item.unit_price }}</span>
                      </div>
                    </div>
                  </details>
                </td>
                <td class="col-status">
                  <span :class="['badge', getOrderStatusClass(order.status)]">
                    {{ t(`status.${order.status.toLowerCase()}`) }}
                  </span>
                </td>
                <td class="col-date">{{ formatDate(order.order_date) }}</td>
                <td class="col-date">{{ formatDate(order.expected_delivery) }}</td>
                <td class="col-value"><strong>{{ currencySymbol }}{{ order.total_value.toLocaleString() }}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- Restocking orders. Kept outside the loading/error chain above and not tied to the
         filter bar: a restocking order has no warehouse or category to filter on. -->
    <section class="card submitted-orders" aria-labelledby="submitted-orders-title">
      <div class="card-header">
        <!-- tabindex -1: focus lands here after Retry, when the button it was on disappears -->
        <h3 id="submitted-orders-title" ref="submittedTitle" class="card-title" tabindex="-1">
          {{ t('orders.submitted.title') }}
        </h3>
      </div>

      <div v-if="submittedLoading" class="loading" role="status">{{ t('orders.submitted.loading') }}</div>

      <div v-else-if="submittedError" class="error submitted-error" role="alert">
        <p>{{ t('orders.submitted.loadError') }}</p>
        <button type="button" class="submitted-retry" @click="retrySubmittedOrders">
          {{ t('orders.submitted.retry') }}
        </button>
      </div>

      <div v-else-if="submittedOrders.length === 0" class="submitted-empty">
        <p>{{ t('orders.submitted.empty') }}</p>
        <router-link to="/restocking" class="submitted-link">{{ t('orders.submitted.goToRestocking') }}</router-link>
      </div>

      <ul v-else class="submitted-list">
        <li v-for="order in submittedOrders" :key="order.id" class="submitted-order">
          <div class="submitted-order-head">
            <strong class="submitted-number">{{ order.order_number }}</strong>
            <span class="badge info">{{ submittedStatusText(order.status) }}</span>
          </div>
          <dl class="submitted-facts">
            <div class="submitted-fact">
              <dt>{{ t('orders.submitted.submittedOn') }}</dt>
              <dd>{{ formatRestockingDate(order.submitted_at, 'local') }}</dd>
            </div>
            <div class="submitted-fact">
              <dt>{{ t('orders.submitted.items') }}</dt>
              <dd>{{ submittedItemsText(order) }}</dd>
            </div>
            <div class="submitted-fact">
              <dt>{{ t('orders.submitted.total') }}</dt>
              <dd>{{ formatMoney(order.total_cost) }}</dd>
            </div>
            <div class="submitted-fact">
              <dt>{{ t('orders.submitted.leadTime') }}</dt>
              <dd>{{ daysText(order.lead_time_days) }}</dd>
            </div>
            <div class="submitted-fact">
              <dt>{{ t('orders.submitted.expectedDelivery') }}</dt>
              <dd>{{ formatRestockingDate(order.expected_delivery) }}</dd>
            </div>
          </dl>
        </li>
      </ul>
    </section>
  </div>
</template>

<script>
import { ref, onMounted, watch, computed, nextTick } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'
import { formatCurrencyWithDecimals } from '../utils/currency'
import { formatDeliveryDate } from '../utils/date'

export default {
  name: 'Orders',
  setup() {
    const { t, currentCurrency, currentLocale, translateProductName, translateCustomerName } = useI18n()

    const currencySymbol = computed(() => {
      return currentCurrency.value === 'JPY' ? '¥' : '$'
    })
    const loading = ref(true)
    const error = ref(null)
    const orders = ref([])

    // Use shared filters
    const {
      selectedPeriod,
      selectedLocation,
      selectedCategory,
      selectedStatus,
      getCurrentFilters
    } = useFilters()

    const loadOrders = async () => {
      try {
        loading.value = true
        const filters = getCurrentFilters()
        const fetchedOrders = await api.getOrders(filters)

        // Sort orders by order_date (earliest first)
        orders.value = fetchedOrders.sort((a, b) => {
          const dateA = new Date(a.order_date)
          const dateB = new Date(b.order_date)
          return dateA - dateB
        })
      } catch (err) {
        error.value = 'Failed to load orders: ' + err.message
      } finally {
        loading.value = false
      }
    }

    // Watch for filter changes and reload data
    // (restocking orders are not filtered, so only loadOrders reacts here)
    watch([selectedPeriod, selectedLocation, selectedCategory, selectedStatus], () => {
      loadOrders()
    })

    // Submitted restocking orders: loaded when the page opens, newest first (API order)
    const submittedOrders = ref([])
    const submittedLoading = ref(true)
    const submittedError = ref(false)
    const submittedTitle = ref(null)

    const loadSubmittedOrders = async () => {
      submittedLoading.value = true
      submittedError.value = false
      try {
        submittedOrders.value = await api.getRestockingOrders()
      } catch (err) {
        submittedError.value = true
        console.error('Failed to load restocking orders:', err)
      } finally {
        submittedLoading.value = false
      }
    }

    // The Retry button disappears as soon as the reload starts; without this the focus would fall
    // back to <body>. The section title is a stable place to put it.
    const retrySubmittedOrders = async () => {
      loadSubmittedOrders()
      await nextTick()
      if (submittedTitle.value) submittedTitle.value.focus()
    }

    const formatMoney = (amount) => formatCurrencyWithDecimals(amount, currentCurrency.value, 2)

    // submitted_at is an instant (ISO with a time zone): show the day in the user's own zone, so
    // "local". expected_delivery is a UTC calendar date computed by the API: keep the default (UTC).
    const formatRestockingDate = (value, timeZone) => formatDeliveryDate(value, currentLocale.value, timeZone) || '-'

    const daysText = (count) => t(count === 1 ? 'orders.submitted.daysOne' : 'orders.submitted.daysOther', { count })

    const submittedStatusText = (status) => {
      return status === 'Submitted' ? t('orders.submitted.status.submitted') : status
    }

    const submittedItemsText = (order) => {
      const itemCount = order.items.length
      const unitCount = order.items.reduce((sum, item) => sum + item.quantity, 0)
      return t('orders.submitted.itemsAndUnits', {
        items: t(itemCount === 1 ? 'orders.submitted.itemsOne' : 'orders.submitted.itemsOther', { count: itemCount }),
        units: t(unitCount === 1 ? 'orders.submitted.unitsOne' : 'orders.submitted.unitsOther', { count: unitCount })
      })
    }

    const getOrdersByStatus = (status) => {
      return orders.value.filter(order => order.status === status)
    }

    const getOrderStatusClass = (status) => {
      const statusMap = {
        'Delivered': 'success',
        'Shipped': 'info',
        'Processing': 'warning',
        'Backordered': 'danger'
      }
      return statusMap[status] || 'info'
    }

    const formatDate = (dateString) => {
      const { currentLocale } = useI18n()
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      return new Date(dateString).toLocaleDateString(locale, {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    onMounted(() => {
      loadOrders()
      loadSubmittedOrders()
    })

    return {
      t,
      loading,
      error,
      orders,
      getOrdersByStatus,
      getOrderStatusClass,
      formatDate,
      submittedOrders,
      submittedLoading,
      submittedError,
      submittedTitle,
      loadSubmittedOrders,
      retrySubmittedOrders,
      formatMoney,
      formatRestockingDate,
      daysText,
      submittedStatusText,
      submittedItemsText,
      currencySymbol,
      translateProductName,
      translateCustomerName
    }
  }
}
</script>

<style scoped>
/* Fixed table layout to prevent column shifting */
.orders-table {
  table-layout: fixed;
  width: 100%;
}

/* Column widths */
.col-order-number {
  width: 130px;
}

.col-customer {
  width: 180px;
}

.col-items {
  width: 200px;
}

.col-status {
  width: 130px;
}

.col-date {
  width: 140px;
}

.col-value {
  width: 120px;
}

/* Items details styling */
.items-details {
  position: relative;
}

.items-summary {
  cursor: pointer;
  color: #3b82f6;
  font-weight: 500;
  list-style: none;
  user-select: none;
  display: inline-block;
}

.items-summary::-webkit-details-marker {
  display: none;
}

.items-summary::before {
  content: '▶';
  display: inline-block;
  margin-right: 0.375rem;
  font-size: 0.75rem;
  transition: transform 0.2s;
}

.items-details[open] .items-summary::before {
  transform: rotate(90deg);
}

.items-summary:hover {
  color: #2563eb;
  text-decoration: underline;
}

/* Dropdown container */
.items-dropdown {
  position: absolute;
  top: 100%;
  left: 0;
  margin-top: 0.5rem;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
  padding: 0.75rem;
  z-index: 10;
  min-width: 300px;
  max-width: 400px;
}

.item-entry {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0.5rem;
  border-bottom: 1px solid #f1f5f9;
}

.item-entry:last-child {
  border-bottom: none;
}

.item-name {
  font-size: 0.875rem;
  font-weight: 500;
  color: #0f172a;
}

.item-meta {
  font-size: 0.813rem;
  color: #64748b;
}

/* Submitted restocking orders: one stacked card per order, no wide table */
.submitted-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.submitted-order {
  padding: 1rem;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.submitted-order-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
}

.submitted-number {
  font-size: 1rem;
  color: #0f172a;
}

.submitted-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
  gap: 0.75rem 1.5rem;
}

.submitted-fact dt {
  font-size: 0.75rem;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 0.25rem;
}

.submitted-fact dd {
  font-size: 0.938rem;
  font-weight: 500;
  color: #0f172a;
}

.submitted-empty {
  padding: 1.5rem 1rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

.submitted-empty p {
  margin-bottom: 0.5rem;
}

.submitted-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  color: #2563eb;
  font-weight: 600;
}

.submitted-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
}

.submitted-retry {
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
}

.submitted-retry:hover {
  background: #e2e8f0;
  border-color: #cbd5e1;
}
</style>
