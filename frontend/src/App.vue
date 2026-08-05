<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { healthApi } from './services/api'

const route = useRoute()
const router = useRouter()
const isBackendAlive = ref(false)

const isLoginPage = computed(() => route.name === 'login')
const user = computed(() => {
  try {
    return JSON.parse(localStorage.getItem('user') || 'null')
  } catch { return null }
})

function logout() {
  localStorage.removeItem('token')
  localStorage.removeItem('user')
  router.push('/login')
}

onMounted(async () => {
  isBackendAlive.value = await healthApi.check()
  setInterval(async () => {
    isBackendAlive.value = await healthApi.check()
  }, 30000)
})
</script>

<template>
  <div class="app">
    <header v-if="!isLoginPage" class="app-header">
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
        <router-link to="/knowledge-bases" :class="['nav-link', { active: route.path === '/knowledge-bases' }]">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>
            <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>
          </svg>
          知识库
        </router-link>
      </nav>
      <div class="header-right">
        <span :class="['status-dot', isBackendAlive ? 'alive' : 'dead']"></span>
        <span class="status-text">{{ isBackendAlive ? 'Connected' : 'Disconnected' }}</span>
        <span v-if="user" class="user-info">
          <span class="username">{{ user.username }}</span>
          <span class="role-badge">{{ user.role }}</span>
          <button class="logout-btn" @click="logout">退出</button>
        </span>
      </div>
    </header>

    <main :class="['app-main', { 'login-main': isLoginPage }]">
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

.user-info {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-left: 12px;
  padding-left: 12px;
  border-left: 1px solid #93c5fd;
}

.username {
  font-size: 12px;
  font-weight: 600;
  color: #1e40af;
}

.role-badge {
  font-size: 10px;
  padding: 2px 6px;
  border-radius: 4px;
  background: #3b82f6;
  color: white;
  font-weight: 500;
}

.logout-btn {
  font-size: 11px;
  padding: 4px 10px;
  border: 1px solid #93c5fd;
  border-radius: 4px;
  background: white;
  color: #3b82f6;
  cursor: pointer;
  font-family: 'JetBrains Mono', monospace;
  transition: all 0.15s;
}

.logout-btn:hover {
  background: #3b82f6;
  color: white;
}

.app-main {
  flex: 1;
  overflow: hidden;
}

.app-main.login-main {
  overflow: auto;
}
</style>
