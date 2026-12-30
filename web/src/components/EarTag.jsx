/** A yellow Irish-style ear tag carrying a cow's management number: the one visual motif for animals. */
export default function EarTag({ n, size = 'md', label }) {
  const s = size === 'lg' ? 'min-w-[3.25rem] px-2.5 pt-3 pb-1.5 text-2xl' : size === 'sm' ? 'min-w-[2.1rem] px-1.5 pt-2 pb-0.5 text-sm' : 'min-w-[2.6rem] px-2 pt-2.5 pb-1 text-base'
  return (
    <span
      role="img"
      className={`eartag tnum relative inline-flex select-none justify-center font-semibold leading-none ${s}`}
      aria-label={label ?? (typeof n === 'number' || /^\d+$/.test(String(n)) ? `cow ${n}` : String(n))}
    >
      <span aria-hidden>{n}</span>
    </span>
  )
}
