import { watch, ref, toValue, onMounted, onBeforeUnmount } from 'vue'

// Keyboard and focus logic shared by the modals opened from the header profile menu
// (ProfileDetailsModal, TasksModal): focus moves into the dialog when it opens and returns to
// the element that opened it when it closes, Tab stays inside the dialog, Escape closes it.
//
// Expected markup, on the element that carries role="dialog":
//   ref="dialogRef" tabindex="-1" aria-modal="true" :aria-labelledby="titleId"
// plus :id="titleId" on the element that holds the title.
//
// `isOpen` is a ref or a getter (e.g. () => props.isOpen). `onClose` asks the parent to close
// (usually emit('close')): this composable never closes anything itself, because the parent
// flipping `isOpen` is what triggers the focus restoration, whichever way the dialog was closed.

// Module-level counter instead of useId(), which only exists from Vue 3.5 (package.json
// allows ^3.4.21). State is per call otherwise, so two modals never share anything.
let nextTitleId = 0

const FOCUSABLE_SELECTOR = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])'
].join(',')

export function useModalDialog(isOpen, onClose) {
  const dialogRef = ref(null)
  const titleId = `modal-title-${++nextTitleId}`

  let isActive = false
  let opener = null
  let observer = null

  // Evaluated on every Tab press, not cached: the list changes while the dialog is open
  // (the "Add Task" button toggles disabled, tasks are added and removed).
  // getClientRects() is empty for elements that are not rendered (display: none).
  const getFocusable = () =>
    Array.from(dialogRef.value?.querySelectorAll(FOCUSABLE_SELECTOR) ?? [])
      .filter(el => el.getClientRects().length > 0)

  // Listens on document, not on the dialog: focus can fall back to <body> while the dialog is
  // open (e.g. deleting a task removes the focused button), and Escape and Tab must still work.
  const handleKeydown = (event) => {
    // Leave browser and OS shortcuts alone. Alt is only ignored for Escape: Alt+Tab is taken
    // by the OS before the page sees it, but Option+Tab is how Safari on macOS reaches buttons
    // and links, so it must still be trapped.
    if (event.ctrlKey || event.metaKey) return

    if (event.key === 'Escape') {
      if (event.altKey) return
      // Escape cancels an IME composition (the app has a Japanese locale), and a widget
      // inside the dialog may already have used the key: in both cases do not close.
      // Safari fires compositionend before this keydown, so isComposing is already false:
      // keyCode 229 (deprecated, but the only signal left there) is the second check.
      if (event.isComposing || event.keyCode === 229 || event.defaultPrevented) return
      event.preventDefault()
      onClose()
      return
    }

    if (event.key !== 'Tab' || !dialogRef.value) return

    const focusable = getFocusable()
    // Nothing to tab to: keep focus on the dialog itself
    if (focusable.length === 0) {
      event.preventDefault()
      dialogRef.value.focus()
      return
    }

    const first = focusable[0]
    const last = focusable[focusable.length - 1]
    const active = document.activeElement
    const isInside = dialogRef.value.contains(active)

    // Only wrap at the two ends (or when focus is outside the dialog): in between, the native
    // Tab order is already correct. `active === dialogRef.value` is the state right after
    // opening, when Shift+Tab would otherwise leave the dialog backwards.
    if (event.shiftKey) {
      if (!isInside || active === first || active === dialogRef.value) {
        event.preventDefault()
        last.focus()
      }
    } else if (!isInside || active === last) {
      event.preventDefault()
      first.focus()
    }
  }

  // Safety net for focus that arrives without a Tab keydown the page can use: coming back from
  // the browser UI (address bar), or leaving the last control that Tab reaches when the real
  // last one is a button (Safari does not Tab to buttons by default, so the wrap above never
  // sees `last` focused). Handled like a wrap: back to the first control.
  const handleFocusin = (event) => {
    if (!dialogRef.value || dialogRef.value.contains(event.target)) return
    const target = getFocusable()[0] ?? dialogRef.value
    target.focus()
  }

  // Safety net for the focused element disappearing while the dialog is open (deleting a task
  // from the keyboard removes its own button). The browser then falls back to <body>: screen
  // readers go silent and nothing shows where the user is. Put focus back on the dialog itself.
  // A caller that knows a better target (e.g. the next row) can focus it afterwards: its
  // nextTick continuation runs after this observer callback.
  const rescueLostFocus = () => {
    const active = document.activeElement
    if (!active || active === document.body || !active.isConnected) dialogRef.value?.focus()
  }

  const activate = () => {
    if (isActive) return
    isActive = true
    // Opener = whatever has focus at that moment. For the profile menu it is the trigger,
    // because ProfileMenu restores focus to it before emitting the event that opens the modal.
    opener = document.activeElement
    document.addEventListener('keydown', handleKeydown)
    document.addEventListener('focusin', handleFocusin)
    if (dialogRef.value) {
      observer = new MutationObserver(rescueLostFocus)
      observer.observe(dialogRef.value, { childList: true, subtree: true })
    }
    // The container, not the first control: screen readers announce the dialog name, and in
    // TasksModal the text input would receive the keyup of the Enter that activated the menu item.
    dialogRef.value?.focus()
  }

  const deactivate = () => {
    if (!isActive) return
    isActive = false
    // Remove both listeners before restoring focus: the opener is outside the dialog
    document.removeEventListener('keydown', handleKeydown)
    document.removeEventListener('focusin', handleFocusin)
    observer?.disconnect()
    observer = null
    // The opener can have left the page in the meantime
    if (opener?.isConnected) opener.focus()
    opener = null
  }

  // flush 'post': the dialog is rendered with v-if, so dialogRef is only set after the DOM update
  watch(isOpen, (open) => (open ? activate() : deactivate()), { flush: 'post' })

  // A parent can mount the component with isOpen already true (the watcher does not fire then)
  onMounted(() => {
    if (toValue(isOpen)) activate()
  })

  // Parent unmounted while the dialog is open: release the document listener and give focus back
  onBeforeUnmount(deactivate)

  return {
    dialogRef,
    titleId
  }
}
