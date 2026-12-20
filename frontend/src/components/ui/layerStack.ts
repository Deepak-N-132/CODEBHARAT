let openModalCount = 0;
let scrollLockCount = 0;
let savedBodyOverflow = '';

export function registerOpenModal(): () => void {
  openModalCount += 1;
  return () => {
    openModalCount = Math.max(0, openModalCount - 1);
  };
}

export function hasOpenModal(): boolean {
  return openModalCount > 0;
}

export function lockBodyScroll(): () => void {
  if (scrollLockCount === 0) {
    savedBodyOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
  }
  scrollLockCount += 1;
  return () => {
    scrollLockCount = Math.max(0, scrollLockCount - 1);
    if (scrollLockCount === 0) {
      document.body.style.overflow = savedBodyOverflow;
    }
  };
}
