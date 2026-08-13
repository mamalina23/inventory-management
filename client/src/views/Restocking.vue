<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading && !hasLoadedOnce" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="card budget-card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budgetLabel') }}</h3>
        </div>
        <div class="budget-row">
          <input
            type="range"
            v-model.number="budget"
            min="0"
            max="100000"
            step="500"
            class="budget-slider"
          />
          <div class="budget-value">{{ currencySymbol }}{{ budget.toLocaleString() }}</div>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.selectedCount') }}</div>
          <div class="stat-value">{{ selectedItems.length }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.totalCost') }}</div>
          <div class="stat-value">{{ currencySymbol }}{{ totalCostOfSelected.toLocaleString() }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.budget') }}</div>
          <div class="stat-value">{{ currencySymbol }}{{ budget.toLocaleString() }}</div>
        </div>
        <div class="stat-card" :class="{ warning: remainingBudget < 0 }">
          <div class="stat-label">{{ t('restocking.remainingBudget') }}</div>
          <div class="stat-value">{{ currencySymbol }}{{ remainingBudget.toLocaleString() }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendedItems') }} ({{ recommendations.length }})</h3>
        </div>

        <div v-if="recommendations.length === 0" class="empty-state">
          {{ t('restocking.noRecommendations') }}
        </div>
        <div v-else>
          <div class="table-container">
            <table>
              <thead>
                <tr>
                  <th class="col-check"></th>
                  <th>{{ t('restocking.table.sku') }}</th>
                  <th>{{ t('restocking.table.itemName') }}</th>
                  <th>{{ t('restocking.table.category') }}</th>
                  <th>{{ t('restocking.table.warehouse') }}</th>
                  <th>{{ t('restocking.table.quantityOnHand') }}</th>
                  <th>{{ t('restocking.table.forecastedDemand') }}</th>
                  <th>{{ t('restocking.table.shortfall') }}</th>
                  <th>{{ t('restocking.table.recommendedQty') }}</th>
                  <th>{{ t('restocking.table.unitCost') }}</th>
                  <th>{{ t('restocking.table.lineCost') }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in recommendations" :key="item.sku">
                  <td class="col-check">
                    <input
                      type="checkbox"
                      :checked="checkedSkus.has(item.sku)"
                      @change="toggleItem(item.sku)"
                      class="restock-checkbox"
                    />
                  </td>
                  <td><strong>{{ item.sku }}</strong></td>
                  <td>{{ translateProductName(item.name) }}</td>
                  <td>{{ item.category }}</td>
                  <td>{{ translateWarehouse(item.warehouse) }}</td>
                  <td>{{ item.quantity_on_hand }}</td>
                  <td>{{ item.forecasted_demand }}</td>
                  <td>{{ item.shortfall }}</td>
                  <td><strong>{{ item.recommended_quantity }}</strong></td>
                  <td>{{ currencySymbol }}{{ item.unit_cost.toLocaleString() }}</td>
                  <td>{{ currencySymbol }}{{ item.line_cost.toLocaleString() }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="place-order-footer">
            <div v-if="successMessage" class="success-message">{{ successMessage }}</div>
            <div v-if="submitError" class="error">{{ submitError }}</div>
            <button
              class="place-order-btn"
              :disabled="!canPlaceOrder"
              @click="placeOrder"
            >
              {{ placing ? t('restocking.placingOrder') : t('restocking.placeOrderButton') }}
            </button>
          </div>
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

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, translateProductName, translateWarehouse } = useI18n()

    const currencySymbol = computed(() => {
      return currentCurrency.value === 'JPY' ? '¥' : '$'
    })

    const loading = ref(true)
    const hasLoadedOnce = ref(false)
    const error = ref(null)
    const recommendations = ref([])
    const checkedSkus = ref(new Set())
    const budget = ref(20000)
    const placing = ref(false)
    const successMessage = ref('')
    const submitError = ref(null)

    const { selectedLocation, selectedCategory, getCurrentFilters } = useFilters()

    const loadRecommendations = async () => {
      try {
        loading.value = true
        error.value = null
        const filters = getCurrentFilters()
        const data = await api.getRestockingRecommendations(budget.value, {
          warehouse: filters.warehouse,
          category: filters.category
        })
        recommendations.value = data.items
        checkedSkus.value = new Set(data.items.map(item => item.sku))
      } catch (err) {
        error.value = 'Failed to load restocking recommendations: ' + err.message
      } finally {
        loading.value = false
        hasLoadedOnce.value = true
      }
    }

    let debounceTimer = null
    const scheduleLoad = () => {
      if (debounceTimer) clearTimeout(debounceTimer)
      debounceTimer = setTimeout(loadRecommendations, 300)
    }

    watch([selectedLocation, selectedCategory, budget], scheduleLoad)

    const toggleItem = (sku) => {
      const next = new Set(checkedSkus.value)
      if (next.has(sku)) {
        next.delete(sku)
      } else {
        next.add(sku)
      }
      checkedSkus.value = next
    }

    const selectedItems = computed(() => {
      return recommendations.value.filter(item => checkedSkus.value.has(item.sku))
    })

    const totalCostOfSelected = computed(() => {
      return selectedItems.value.reduce((sum, item) => sum + item.line_cost, 0)
    })

    const remainingBudget = computed(() => budget.value - totalCostOfSelected.value)

    const canPlaceOrder = computed(() => selectedItems.value.length > 0 && !placing.value)

    const placeOrder = async () => {
      if (!canPlaceOrder.value) return

      try {
        placing.value = true
        submitError.value = null
        successMessage.value = ''

        const filters = getCurrentFilters()
        const payload = {
          budget: budget.value,
          items: selectedItems.value.map(item => ({
            sku: item.sku,
            name: item.name,
            quantity: item.recommended_quantity,
            unit_cost: item.unit_cost,
            line_cost: item.line_cost
          })),
          warehouse: filters.warehouse !== 'all' ? filters.warehouse : null,
          category: filters.category !== 'all' ? filters.category : null
        }

        const order = await api.createRestockingOrder(payload)
        successMessage.value = t('restocking.orderPlaced', { leadTime: order.lead_time_days })
        await loadRecommendations()
      } catch (err) {
        submitError.value = 'Failed to place order: ' + err.message
      } finally {
        placing.value = false
      }
    }

    onMounted(loadRecommendations)

    return {
      t,
      loading,
      hasLoadedOnce,
      error,
      recommendations,
      checkedSkus,
      budget,
      placing,
      successMessage,
      submitError,
      toggleItem,
      selectedItems,
      totalCostOfSelected,
      remainingBudget,
      canPlaceOrder,
      placeOrder,
      currencySymbol,
      translateProductName,
      translateWarehouse
    }
  }
}
</script>

<style scoped>
.budget-card {
  margin-bottom: 1.5rem;
}

.budget-row {
  display: flex;
  align-items: center;
  gap: 1.5rem;
}

.budget-slider {
  flex: 1;
  accent-color: #2563eb;
  height: 6px;
  cursor: pointer;
}

.budget-value {
  font-size: 1.5rem;
  font-weight: 700;
  color: #0f172a;
  min-width: 120px;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.col-check {
  width: 40px;
}

.restock-checkbox {
  width: 18px;
  height: 18px;
  cursor: pointer;
  accent-color: #2563eb;
}

.place-order-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 1.25rem;
  margin-top: 1.25rem;
  padding-top: 1.25rem;
  border-top: 1px solid #e2e8f0;
}

.success-message {
  color: #059669;
  font-weight: 600;
  font-size: 0.875rem;
}

.place-order-btn {
  padding: 0.75rem 1.75rem;
  background: #2563eb;
  color: white;
  border: none;
  border-radius: 8px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.2s ease;
  white-space: nowrap;
}

.place-order-btn:hover:not(:disabled) {
  background: #1d4ed8;
}

.place-order-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.empty-state {
  text-align: center;
  padding: 3rem;
  color: #64748b;
  font-style: italic;
}
</style>
