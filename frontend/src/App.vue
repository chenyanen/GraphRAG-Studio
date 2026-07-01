<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { healthApi } from './services/api'

const route = useRoute()
const isBackendAlive = ref(false)

onMounted(async () => {
  isBackendAlive.value = await healthApi.check()
  setInterval(async () => {
    isBackendAlive.value = await healthApi.check()
  }, 30000)
})
</script>

<template>
  <div class="app">
    <header class="app-header">
      <div class="header-left">
        <h1>RAG Knowledge Base</h1>
        <span class="subtitle">Retrieval-Augmented Generation System</span>
      </div>
      <nav class="header-nav">
        <router-link to="/" :class="['nav-link', { active: route.path === '/' }]">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
          </svg>
          对话
        </router-link>
        <router-link to="/documents" :class="['nav-link', { active: route.path === '/documents' }]">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
            <polyline points="14 2 14 8 20 8"/>
            <line x1="16" y1="13" x2="8" y2="13"/>
            <line x1="16" y1="17" x2="8" y2="17"/>
            <polyline points="10 9 9 9 8 9"/>
          </svg>
          文档
        </router-link>
        <router-link to="/graph" :class="['nav-link', { active: route.path === '/graph' }]">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <circle cx="12" cy="5" r="3"/>
            <circle cx="5" cy="19" r="3"/>
            <circle cx="19" cy="19" r="3"/>
            <line x1="10.5" y1="6.5" x2="6.5" y2="17"/>
            <line x1="13.5" y1="6.5" x2="17.5" y2="17"/>
            <line x1="7" y1="17" x2="17" y2="17"/>
          </svg>
          图谱
        </router-link>
      </nav>
      <div class="header-right">
        <span :class="['status-dot', isBackendAlive ? 'alive' : 'dead']"></span>
        <span class="status-text">{{ isBackendAlive ? 'Connected' : 'Disconnected' }}</span>
      </div>
    </header>

    <main class="app-main">
      <router-view />
    </main>
  </div>
</template>

<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&display=swap');

* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: 'JetBrains Mono', monospace;
  background: #e8f4fd;
  color: #1e3a5f;
  min-height: 100vh;
}

.app {
  display: flex;
  flex-direction: column;
  height: 100vh;
}

.app-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 24px;
  background: #dbeafe;
  border-bottom: 1px solid #93c5fd;
}

.header-left {
  display: flex;
  align-items: baseline;
  gap: 12px;
}

.header-left h1 {
  font-size: 16px;
  font-weight: 700;
  color: #1e40af;
}

.header-left .subtitle {
  font-size: 10px;
  color: #3b82f6;
}

.header-nav {
  display: flex;
  gap: 4px;
}

.nav-link {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 500;
  color: #3b82f6;
  text-decoration: none;
  transition: all 0.15s;
}

.nav-link:hover {
  background: rgba(59, 130, 246, 0.1);
}

.nav-link.active {
  background: #3b82f6;
  color: white;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.status-dot.alive {
  background: #22c55e;
  box-shadow: 0 0 8px #22c55e;
}

.status-dot.dead {
  background: #ef4444;
  box-shadow: 0 0 8px #ef4444;
}

.status-text {
  font-size: 11px;
  color: #3b82f6;
}

.app-main {
  flex: 1;
  overflow: hidden;
}
</style>
