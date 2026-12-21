import { useId } from 'react'

// As Duas Árvores de Valinor: Telperion (prata) e Laurelin (ouro).
// tone="light" é para fundos claros; tone="dark", para fundos escuros.
export default function ValinorMark({ size = 40, tone = 'light', title }) {
  const uid = useId().replace(/:/g, '')
  const dark = tone === 'dark'
  const silver = dark ? ['#E6EDF6', '#8FA5C4'] : ['#C5D2E3', '#6F87A8']
  const gold = dark ? ['#F6DC95', '#C79A3A'] : ['#F2D68A', '#C08F2E']
  const silverTrunk = dark ? '#B9C7DA' : '#6F87A8'
  const goldTrunk = dark ? '#E2BE6A' : '#B8892B'
  const separator = dark ? '#0F1B2D' : '#FAF7F0'
  const vein = dark ? '#0F1B2D' : '#FFFFFF'
  const veinOpacity = dark ? 0.28 : 0.6
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 72 72"
      role={title ? 'img' : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
    >
      <defs>
        <linearGradient id={`${uid}s`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={silver[0]} />
          <stop offset="1" stopColor={silver[1]} />
        </linearGradient>
        <linearGradient id={`${uid}g`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={gold[0]} />
          <stop offset="1" stopColor={gold[1]} />
        </linearGradient>
      </defs>
      <path d="M24 4 C40 14 44 34 24 50 C4 34 8 14 24 4Z" fill={`url(#${uid}s)`} />
      <path d="M24 12 V46" stroke={vein} strokeOpacity={veinOpacity} strokeWidth="1.6" strokeLinecap="round" />
      <path d="M24 50 V63" stroke={silverTrunk} strokeWidth="3" strokeLinecap="round" />
      <path d="M48 8 C65 19 68 40 48 56 C28 40 31 19 48 8Z" fill={`url(#${uid}g)`} stroke={separator} strokeWidth="2" />
      <path d="M48 17 V52" stroke={vein} strokeOpacity={veinOpacity} strokeWidth="1.6" strokeLinecap="round" />
      <path d="M48 56 V63" stroke={goldTrunk} strokeWidth="3" strokeLinecap="round" />
      <path d="M12 66.5 H60" stroke={silverTrunk} strokeOpacity=".6" strokeWidth="2" strokeLinecap="round" />
    </svg>
  )
}
