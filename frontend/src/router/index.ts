import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('../views/LoginView.vue'),
    },
    {
      path: '/',
      name: 'chat',
      component: () => import('../views/ChatView.vue'),
    },
    {
      path: '/documents',
      redirect: '/knowledge-bases',
    },
    {
      path: '/documents/:id',
      name: 'document-detail',
      component: () => import('../views/DocumentDetailView.vue'),
    },
    {
      path: '/graph',
      name: 'graph',
      component: () => import('../views/GraphView.vue'),
    },
    {
      path: '/knowledge-bases',
      name: 'knowledge-bases',
      component: () => import('../views/KBView.vue'),
    },
  ],
})

// Route guard: redirect to login if no token
router.beforeEach((to) => {
  const token = localStorage.getItem('token')
  if (to.name !== 'login' && !token) {
    return { name: 'login' }
  }
})

export default router
