import { t } from './i18n';
import * as D from '@radix-ui/react-dialog';
import * as T from '@radix-ui/react-tooltip';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
const kinds = { primary: 'bg-orange', secondary: 'bg-green text-beige', ghost: 'bg-paper', destructive: 'bg-error text-paper' };
export const Button = ({ kind = 'ghost', className = '', ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: keyof typeof kinds }) =>
  <button type="button" {...p} className={`min-h-11 min-w-11 border-[3px] border-ink px-4 font-extrabold shadow-hard transition duration-150 ease-linear active:translate-x-1 active:translate-y-1 active:shadow-press disabled:bg-disabled disabled:text-ink ${kinds[kind]} ${className}`} />;
export const Card = ({ children, className = '' }: { children: ReactNode; className?: string }) =>
  <section className={`mb-6 border-4 border-ink bg-beige p-4 shadow-hard ${className}`}>{children}</section>;
export const Tip = ({ label, children }: { label: string; children: ReactNode }) =>
  <T.Root><T.Trigger asChild>{children}</T.Trigger><T.Portal><T.Content className="z-50 bg-ink px-2 py-1 text-sm text-paper">{label}</T.Content></T.Portal></T.Root>;
export const Modal = ({ trigger, title, children, full, ...root }: { trigger?: ReactNode; title: string; children: ReactNode; full?: boolean; open?: boolean; onOpenChange?: (o: boolean) => void }) =>
  <D.Root {...root}>{trigger && <D.Trigger asChild>{trigger}</D.Trigger>}<D.Portal><D.Overlay className="fixed inset-0 z-30 bg-ink/60" />
    <D.Content aria-describedby={undefined} className={`fixed inset-x-0 bottom-0 z-40 ${full ? 'h-[100dvh]' : 'max-h-[90dvh]'} overflow-auto border-t-[6px] border-ink bg-paper p-6 sm:inset-x-auto sm:bottom-auto sm:left-1/2 sm:top-1/2 sm:w-96 sm:-translate-x-1/2 sm:-translate-y-1/2 sm:border-[6px]`}>
      <D.Title className="mb-4 text-xl font-black">{title}</D.Title>{children}<D.Close asChild><Button className="mt-4">{t('Close')}</Button></D.Close></D.Content></D.Portal></D.Root>;
