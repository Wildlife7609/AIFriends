import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory('/'),
  routes: [
    { path: '/', name: 'homepage', component: () => import('@/views/homepage/HomepageIndex.vue'), meta: { requiresAuth: false } },
    { path: '/friend', name: 'friend', component: () => import('@/views/friend/FriendIndex.vue'), meta: { requiresAuth: true } },
    { path: '/create', name: 'create', component: () => import('@/views/create/character/CreateCharacter.vue'), meta: { requiresAuth: true } },
    { path: '/update/:character_id', name: 'update-character', component: () => import('@/views/create/character/UpdateCharacter.vue'), meta: { requiresAuth: true } },
    { path: '/profile', name: 'profile', component: () => import('@/views/user/profile/ProfileIndex.vue'), meta: { requiresAuth: true } },
    { path: '/login', name: 'login', component: () => import('@/views/user/account/LoginIndex.vue'), meta: { requiresAuth: false } },
    { path: '/auth/google/complete', name: 'google-complete', component: () => import('@/views/user/account/GoogleComplete.vue'), meta: { requiresAuth: false } },
    { path: '/register', name: 'register', component: () => import('@/views/user/account/RegisterIndex.vue'), meta: { requiresAuth: false } },
    { path: '/space/:user_id', name: 'user-space', component: () => import('@/views/user/space/SpaceIndex.vue'), meta: { requiresAuth: true } },
    { path: '/404', name: '404', component: () => import('@/views/error/NotFoundIndex.vue'), meta: { requiresAuth: false } },
    { path: '/:pathMatch(.*)*', redirect: '/404', meta: { requiresAuth: false } },
  ],
})

import { useUserStore } from '@/stores/user'

router.beforeEach((to, from) => {
  const user = useUserStore()
  if (to.meta.requiresAuth && user.hasPulledUserInfo && !user.isLogin()) {
    return { name: 'login' }
  }
});

export default router;
