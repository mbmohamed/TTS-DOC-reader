import tokens from './src/tokens.json' with { type: 'json' };
const c = n => `var(--${n})`;
export default { content: ['./index.html', './src/**/*.tsx'], theme: { screens: { sm: '640px', xl: '1280px' }, extend: {
  colors: Object.fromEntries(Object.keys(tokens).map(n => [n, c(n)])),
  boxShadow: { hard: '6px 6px 0 var(--ink)', press: '2px 2px 0 var(--ink)' },
  fontFamily: { sans: ['Space Grotesk','Alexandria','system-ui'], display: ['Bricolage Grotesque','Alexandria','system-ui'], mono: ['JetBrains Mono','monospace'] } } } };
