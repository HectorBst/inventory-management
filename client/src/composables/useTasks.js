import { ref, computed } from 'vue'
import { useI18n } from './useI18n'

// Built-in ("mock") tasks shown in the My Tasks modal. Only the title depends on the
// locale; the other fields are static. The mutable parts (deleted, completed) are NOT
// stored here but in the refs below, keyed by task id.
// Ids 1 to 4 must not overlap with the ids of tasks served by the API: isBuiltInTask()
// matches on the id alone, so an API task reusing one of them would be handled locally.
const BUILT_IN_TASKS = [
  {
    id: 1,
    priority: 'high',
    dueDate: '2025-10-08',
    title: { en: 'Review Q4 inventory levels', ja: '第4四半期の在庫レベルを確認' }
  },
  {
    id: 2,
    priority: 'medium',
    dueDate: '2025-10-06',
    title: { en: 'Approve Tokyo warehouse orders', ja: '東京倉庫の注文を承認' }
  },
  {
    id: 3,
    priority: 'medium',
    dueDate: '2025-10-10',
    title: { en: 'Update reorder points for Circuit Boards', ja: '回路基板の再注文点を更新' }
  },
  {
    id: 4,
    priority: 'low',
    dueDate: '2025-10-15',
    title: { en: 'Review monthly spending report', ja: '月次支出レポートを確認' }
  }
]

const BUILT_IN_TASK_IDS = new Set(BUILT_IN_TASKS.map(task => task.id))

// Module-level state, so every consumer (App.vue, ProfileMenu.vue) sees the same tasks.
// It is keyed by task id and does not depend on the locale: a task deleted or completed
// while in English stays deleted or completed after switching to Japanese. It lives in
// memory only, like the rest of this demo's data, and resets on page reload.
const deletedIds = ref(new Set())
const completedIds = ref(new Set())

const { currentLocale } = useI18n()

// Derived from the static definitions, the locale and the state above. A computed must
// not be mutated: callers go through deleteBuiltInTask / toggleBuiltInTask instead.
const builtInTasks = computed(() => {
  return BUILT_IN_TASKS
    .filter(task => !deletedIds.value.has(task.id))
    .map(({ title, ...task }) => ({
      ...task,
      title: title[currentLocale.value] ?? title.en,
      status: completedIds.value.has(task.id) ? 'completed' : 'pending'
    }))
})

const pendingBuiltInTaskCount = computed(() => {
  return builtInTasks.value.filter(task => task.status === 'pending').length
})

// Checks the static definitions, not the visible list: a built-in task that was already
// deleted must never be mistaken for an API task, which would send a DELETE to the backend.
const isBuiltInTask = (taskId) => BUILT_IN_TASK_IDS.has(taskId)

const deleteBuiltInTask = (taskId) => {
  if (!isBuiltInTask(taskId)) return
  deletedIds.value.add(taskId)
}

const toggleBuiltInTask = (taskId) => {
  if (!isBuiltInTask(taskId)) return
  if (completedIds.value.has(taskId)) {
    completedIds.value.delete(taskId)
  } else {
    completedIds.value.add(taskId)
  }
}

export function useTasks() {
  return {
    builtInTasks,
    pendingBuiltInTaskCount,
    isBuiltInTask,
    deleteBuiltInTask,
    toggleBuiltInTask
  }
}
