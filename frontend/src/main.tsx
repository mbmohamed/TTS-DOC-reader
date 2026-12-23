import { createRoot } from 'react-dom/client';
import { BrowserRouter, HashRouter, Route, Routes } from 'react-router-dom';
import type { ComponentType, ReactNode } from 'react';
import { Provider } from '@radix-ui/react-tooltip';
import '@fontsource/jetbrains-mono/400.css';
import '@fontsource/bricolage-grotesque/700.css';
import '@fontsource/bricolage-grotesque/800.css';
import '@fontsource/space-grotesk/500.css';
import '@fontsource/space-grotesk/600.css';
import '@fontsource/space-grotesk/700.css';
import '@fontsource/alexandria/500.css';
import '@fontsource/alexandria/700.css';
import '@fontsource/alexandria/800.css';
import './styles.css';
import tokens from './tokens.json';
Object.entries(tokens).forEach(([k, v]) => document.documentElement.style.setProperty('--' + k, v));
import Layout from './Layout';
import { Library, Reader, Voices, Sampler, Settings } from './screens';
// In the Android WebView (file:// assets) hash routing is required;
// on the web, BrowserRouter under the configured base path.
const androidHosted = typeof window !== 'undefined' && (window as unknown as { AndroidBridge?: unknown }).AndroidBridge !== undefined;
const Router = (androidHosted ? HashRouter : BrowserRouter) as unknown as ComponentType<{ basename?: string; children: ReactNode }>;
createRoot(document.getElementById('root')!).render(<Provider><Router {...(androidHosted ? {} : { basename: import.meta.env.BASE_URL })}><Routes><Route element={<Layout />}>
  <Route index element={<Library />} /><Route path="reader" element={<Reader />} /><Route path="voices" element={<Voices />} />
  <Route path="sampler" element={<Sampler />} /><Route path="settings" element={<Settings />} /></Route></Routes></Router></Provider>);
