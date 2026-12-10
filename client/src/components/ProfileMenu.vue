<template>
  <div
    ref="rootRef"
    class="profile-menu"
    @focusout="handleFocusout"
    @keydown="handleKeydown"
  >
    <button
      ref="triggerRef"
      class="profile-button"
      aria-haspopup="menu"
      :aria-expanded="String(isDropdownOpen)"
      @click="toggleDropdown"
    >
      <!-- Decorative: hidden so the initials are not read as part of the button name -->
      <div class="avatar" aria-hidden="true">
        {{ getInitials(currentUser.name) }}
      </div>
      <span class="profile-name">{{ currentUser.name }}</span>
      <svg
        class="chevron"
        :class="{ 'chevron-open': isDropdownOpen }"
        width="16"
        height="16"
        viewBox="0 0 16 16"
        fill="none"
      >
        <path d="M4 6L8 10L12 6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
      </svg>
    </button>

    <div v-if="isDropdownOpen" class="dropdown-menu">
      <div class="dropdown-header">
        <!-- Decorative duplicate of the name shown next to it -->
        <div class="avatar-large" aria-hidden="true">
          {{ getInitials(currentUser.name) }}
        </div>
        <div class="user-info">
          <div class="user-name">{{ currentUser.name }}</div>
          <div class="user-email">{{ currentUser.email }}</div>
        </div>
      </div>

      <div class="dropdown-divider" role="separator"></div>

      <!--
        role="menu" wraps only the items (not the header). The wrapper has no CSS on purpose,
        so the layout is unchanged.
        The bare @mousedown.prevent on each item is intentional: Safari and Firefox on macOS do
        not focus a button on click, so the trigger's focusout would carry relatedTarget=null and
        close the menu on mousedown, before click fires. Preventing mousedown keeps focus on the
        trigger. It is not set on the whole menu so a click on the header still closes it.
      -->
      <div role="menu">
        <button
          class="dropdown-item"
          role="menuitem"
          @mousedown.prevent
          @click="showProfileDetails"
        >
          <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
            <path d="M9 9C10.6569 9 12 7.65685 12 6C12 4.34315 10.6569 3 9 3C7.34315 3 6 4.34315 6 6C6 7.65685 7.34315 9 9 9Z" stroke="currentColor" stroke-width="1.5"/>
            <path d="M15 15C15 12.7909 12.3137 11 9 11C5.68629 11 3 12.7909 3 15" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
          </svg>
          {{ t('profile.profileDetails') }}
        </button>

        <button
          class="dropdown-item"
          role="menuitem"
          @mousedown.prevent
          @click="showTasks"
        >
          <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
            <path d="M15 3H3C2.44772 3 2 3.44772 2 4V14C2 14.5523 2.44772 15 3 15H15C15.5523 15 16 14.5523 16 14V4C16 3.44772 15.5523 3 15 3Z" stroke="currentColor" stroke-width="1.5"/>
            <path d="M6 7L8 9L12 5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          {{ t('profile.myTasks') }}
          <span v-if="pendingTaskCount > 0" class="task-badge">{{ pendingTaskCount }}</span>
        </button>

        <div class="dropdown-divider" role="separator"></div>

        <button
          class="dropdown-item logout"
          role="menuitem"
          @mousedown.prevent
          @click="handleLogout"
        >
          <svg width="18" height="18" viewBox="0 0 18 18" fill="none">
            <path d="M7 15H4C3.44772 15 3 14.5523 3 14V4C3 3.44772 3.44772 3 4 3H7" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
            <path d="M11 12L15 9M15 9L11 6M15 9H7" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          {{ t('profile.logout') }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useAuth } from '../composables/useAuth'
import { useI18n } from '../composables/useI18n'
import { useDropdownMenu } from '../composables/useDropdownMenu'

const { currentUser, logout, getInitials } = useAuth()
const { t } = useI18n()

// rootRef and triggerRef are bound in the template through ref="rootRef" / ref="triggerRef"
const {
  isDropdownOpen,
  rootRef,
  triggerRef,
  toggleDropdown,
  closeAndRestoreFocus,
  handleFocusout,
  handleKeydown
} = useDropdownMenu()
const emit = defineEmits(['show-profile-details', 'show-tasks'])

const pendingTaskCount = computed(() => {
  return currentUser.value.tasks.filter(task => task.status === 'pending').length
})

// Each action closes the menu and restores focus to the trigger first (see useDropdownMenu),
// then runs. The trigger may already be gone after Logout; the composable guards for that.
const showProfileDetails = () => {
  closeAndRestoreFocus()
  emit('show-profile-details')
}

const showTasks = () => {
  closeAndRestoreFocus()
  emit('show-tasks')
}

const handleLogout = () => {
  closeAndRestoreFocus()
  logout()
}
</script>

<style scoped>
.profile-menu {
  position: relative;
}

.profile-button {
  display: flex;
  align-items: center;
  gap: 0.625rem;
  padding: 0.5rem 0.875rem;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  cursor: pointer;
  transition: all 0.2s ease;
  font-family: inherit;
}

.profile-button:hover {
  background: #f8fafc;
  border-color: #cbd5e1;
}

.avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: linear-gradient(135deg, #2563eb 0%, #1e40af 100%);
  color: white;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
  font-size: 0.75rem;
  letter-spacing: 0.025em;
}

.profile-name {
  font-size: 0.875rem;
  font-weight: 500;
  color: #0f172a;
}

.chevron {
  color: #64748b;
  transition: transform 0.2s ease;
}

.chevron-open {
  transform: rotate(180deg);
}

.dropdown-menu {
  position: absolute;
  top: calc(100% + 0.5rem);
  right: 0;
  min-width: 280px;
  background: white;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  box-shadow: 0 10px 25px rgba(0, 0, 0, 0.1);
  z-index: 1000;
  overflow: hidden;
}

.dropdown-header {
  padding: 1rem;
  display: flex;
  gap: 0.875rem;
  align-items: center;
  background: #f8fafc;
}

.avatar-large {
  width: 48px;
  height: 48px;
  border-radius: 50%;
  background: linear-gradient(135deg, #2563eb 0%, #1e40af 100%);
  color: white;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 1rem;
  letter-spacing: 0.025em;
  flex-shrink: 0;
}

.user-info {
  flex: 1;
  min-width: 0;
}

.user-name {
  font-weight: 600;
  color: #0f172a;
  font-size: 0.938rem;
  margin-bottom: 0.25rem;
}

.user-email {
  font-size: 0.813rem;
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dropdown-divider {
  height: 1px;
  background: #e2e8f0;
  margin: 0.5rem 0;
}

.dropdown-item {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 0.75rem;
  padding: 0.75rem 1rem;
  background: none;
  border: none;
  text-align: left;
  cursor: pointer;
  transition: background 0.15s ease;
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 500;
  color: #334155;
}

.dropdown-item:hover {
  background: #f8fafc;
}

.dropdown-item svg {
  color: #64748b;
  flex-shrink: 0;
}

.dropdown-item.logout {
  color: #dc2626;
}

.dropdown-item.logout svg {
  color: #dc2626;
}

.dropdown-item.logout:hover {
  background: #fef2f2;
}

.task-badge {
  margin-left: auto;
  background: #2563eb;
  color: white;
  font-size: 0.75rem;
  font-weight: 600;
  padding: 0.125rem 0.5rem;
  border-radius: 12px;
  min-width: 20px;
  text-align: center;
}
</style>
