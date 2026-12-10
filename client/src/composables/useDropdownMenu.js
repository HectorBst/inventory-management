import { ref, nextTick } from 'vue'

// Keyboard and focus logic shared by the header dropdowns (LanguageSwitcher, ProfileMenu).
// State is created per call (one instance per component), unlike the module-level
// refs of useAuth/useI18n, so two dropdowns never share their open state.
//
// Expected markup: `ref="rootRef"` on the container, `ref="triggerRef"` on the trigger
// button, `role="menuitem"` on each item (rendered with v-if right after the trigger).
export function useDropdownMenu() {
  const isDropdownOpen = ref(false)
  const rootRef = ref(null)
  const triggerRef = ref(null)

  const getItems = () => Array.from(rootRef.value?.querySelectorAll('[role="menuitem"]') ?? [])

  const toggleDropdown = () => {
    isDropdownOpen.value = !isDropdownOpen.value
  }

  const closeDropdown = () => {
    isDropdownOpen.value = false
  }

  // Call this when an item is selected (click, Enter or Space), before running its action.
  // The focused item is destroyed by v-if as soon as the menu closes; without moving focus
  // first it would fall back to <body> and keyboard users would lose their place.
  // Optional chaining: the trigger can be gone (e.g. Logout unmounts it).
  const closeAndRestoreFocus = () => {
    closeDropdown()
    triggerRef.value?.focus()
  }

  // Close only when focus leaves the whole container. Moving focus from the trigger to an
  // item (or back) has relatedTarget inside the root, so the menu stays open. relatedTarget
  // is null when focus goes nowhere (click on a non-focusable area, window blur): close too.
  const handleFocusout = (event) => {
    if (!rootRef.value?.contains(event.relatedTarget)) {
      closeDropdown()
    }
  }

  const openAndFocus = async (position) => {
    isDropdownOpen.value = true
    // The items are rendered with v-if: they only exist after the next DOM update,
    // so wait for it before querying and focusing them.
    await nextTick()
    const items = getItems()
    items[position === 'last' ? items.length - 1 : 0]?.focus()
  }

  // Attached to the root element, so it receives keys from the trigger and from the items.
  // Enter/Space on the trigger keep the native button behaviour (toggle via click) and Tab is
  // not intercepted: the menu follows the trigger in DOM order, so Tab walks into it and out
  // of the last item naturally, which closes the menu through focusout.
  const handleKeydown = (event) => {
    // Leave browser and OS shortcuts alone
    if (event.ctrlKey || event.metaKey || event.altKey) return

    const { key, target } = event

    if (key === 'Escape') {
      if (!isDropdownOpen.value) return
      event.preventDefault()
      closeAndRestoreFocus()
      return
    }

    const isTrigger = target === triggerRef.value
    const items = getItems()
    const index = items.indexOf(target)
    const isItem = index !== -1
    if (!isTrigger && !isItem) return

    const lastIndex = items.length - 1
    let nextIndex

    if (key === 'ArrowDown') {
      if (isTrigger && !isDropdownOpen.value) {
        event.preventDefault()
        openAndFocus('first')
        return
      }
      nextIndex = isItem ? (index + 1) % items.length : 0
    } else if (key === 'ArrowUp') {
      if (isTrigger && !isDropdownOpen.value) {
        event.preventDefault()
        openAndFocus('last')
        return
      }
      nextIndex = isItem ? (index - 1 + items.length) % items.length : lastIndex
    } else if (isItem && key === 'Home') {
      nextIndex = 0
    } else if (isItem && key === 'End') {
      nextIndex = lastIndex
    } else {
      return
    }

    // Prevent page scroll for every key handled here
    event.preventDefault()
    items[nextIndex]?.focus()
  }

  return {
    isDropdownOpen,
    rootRef,
    triggerRef,
    toggleDropdown,
    closeAndRestoreFocus,
    handleFocusout,
    handleKeydown
  }
}
