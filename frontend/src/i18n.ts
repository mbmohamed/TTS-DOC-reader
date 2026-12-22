import { translate } from './core/i18n';
import { useStore } from './store';
export const t = (key: string) => translate(useStore.getState().lang, key);
