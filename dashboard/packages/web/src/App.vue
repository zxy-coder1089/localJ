<script setup lang="ts">
const showcase = import.meta.env.VITE_SHOWCASE === '1'
import { t, locale } from '@/i18n'
import LanguageToggle from '@/components/LanguageToggle.vue'
import en from 'element-plus/es/locale/lang/en'
import zhCn from 'element-plus/es/locale/lang/zh-cn'

import { useRouter, useRoute } from 'vue-router'
import { computed, ref, watchEffect } from 'vue'
import { currentUser, authEnabled, forgetSession } from '@/session'
import { logout as apiLogout } from '@/api/auth'

async function signOut() {
  try { await apiLogout() } catch { /* the session may already be gone */ }
  forgetSession()
  router.replace('/login')
}

const router = useRouter()
const route = useRoute()
const isCover = computed(() => route.meta.layout === 'cover')

const navItems = computed(() =>
  router.getRoutes()
    .filter((r) => r.meta?.title && !r.meta?.hidden)
    .map((r) => ({
      path: r.path,
      title: t(r.meta.title as string),
      icon: r.meta.icon as string,
      children: (r.meta.children as any[]) || null,
    }))
)

const currentTitle = computed(() => t((route.meta?.title as string) || '本地判题'))
watchEffect(() => {
  document.title = `${currentTitle.value} - MCIBench`
})

// 分组默认收起；只有已经处在组内页面时才自动展开，避免当前项被藏起来。
const expanded = ref<Record<string, boolean>>({})
const isOpen = (path: string) => expanded.value[path] === true
const toggle = (path: string) => { expanded.value[path] = !isOpen(path) }


const iconPaths: Record<string, string> = {
  Grid: 'M4 4h7v7H4z M13 4h7v7h-7z M4 13h7v7H4z M13 13h7v7h-7z',
  DataLine: 'M4 4h16v16H4z M4 9h16 M8 13l2 2-2 2 M13 17h3',
  TrendCharts: 'M4 4v16h16 M9 16v-4 M14 16V6 M19 16V9',
  Reading: 'M12 6C9 4 6 4 2 5v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-4-1-7-1-10 1v14',
  Setting: 'M3 7h3 M10 7h11 M3 17h11 M18 17h3 M6 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M14 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
}
</script>

<template>
  <el-config-provider :locale="locale === 'en' ? en : zhCn">
  <router-view v-if="isCover" />
  <div v-else class="app-layout">
    <aside class="app-sidebar">
      <div class="sidebar-logo">
        <div class="logo-icon">L</div>
        <div>
          <div class="logo-text">MCIBench</div>
          <div class="logo-sub">{{ t("多语言代码质量评测") }}</div>
        </div>
      </div>
      <nav class="sidebar-nav">
        <template v-for="item in navItems" :key="item.path">
          <router-link
            v-if="!item.children"
            :to="item.path"
            class="nav-item"
            :class="{ active: route.path === item.path }"
          >
            <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="iconPaths[item.icon] || iconPaths.DataLine" /></svg>
            <span>{{ item.title }}</span>
          </router-link>
          <div v-else class="nav-group">
            <div class="nav-item" :class="{ active: route.path === item.path }" @click="toggle(item.path)">
              <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="iconPaths[item.icon] || iconPaths.DataLine" /></svg>
              <span class="nav-label">{{ item.title }}</span>
              <span class="nav-chevron" :class="{ open: isOpen(item.path) }">▸</span>
            </div>
            <template v-if="isOpen(item.path)">
              <router-link
                v-for="child in item.children"
                :key="child.path"
                :to="child.path"
                class="nav-item nav-child"
                :class="{ active: route.fullPath === child.path }"
              >
                <svg class="nav-icon" viewBox="0 0 24 24" aria-hidden="true"><path :d="iconPaths[child.icon] || iconPaths.DataLine" /></svg>
                <span>{{ t(child.title) }}</span>
              </router-link>
            </template>
          </div>
        </template>
      </nav>
      <router-link to="/" class="back-to-cover">{{ t("← 平台介绍") }}</router-link>
    </aside>

    <div class="app-main">
      <header class="app-header">
        <h2>{{ currentTitle }}</h2>
        <div class="header-actions">
          <LanguageToggle />
          <el-tag v-if="authEnabled && currentUser" type="success" size="small" effect="plain">
            {{ currentUser.username }} · {{ showcase ? (locale === 'en' ? 'Read only' : '只读展示') : currentUser.role }}
          </el-tag>
          <el-button v-if="authEnabled && currentUser" link size="small" @click="signOut">{{ t("退出") }}</el-button>
        </div>
      </header>
      <div class="app-content">
        <router-view v-slot="{ Component }">
          <transition name="fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </div>
    </div>
  </div>
  </el-config-provider>
</template>

<style scoped>
.nav-item {
  text-decoration: none;
}
.nav-group { margin-bottom: 2px; }
.nav-label { flex: 1; }
.nav-chevron { font-size: 10px; opacity: .55; transition: transform .15s ease; }
.nav-chevron.open { transform: rotate(90deg); }
.nav-child { padding-left: 34px; font-size: var(--font-help); font-weight: 400; }
.back-to-cover {
  color: var(--sidebar-text);
  padding: 10px 24px;
  font-size: var(--font-body);
  text-decoration: none;
  border-top: 1px solid rgba(255, 255, 255, .08);
}
.back-to-cover:hover, .back-to-cover:focus-visible {
  color: white;
}
.nav-icon { fill:none; stroke:currentColor; stroke-width:1.7; stroke-linecap:round; stroke-linejoin:round }
.header-actions { display:flex; align-items:center; gap:12px; flex-wrap:wrap }
@media(max-width:1200px) {
  .back-to-cover { grid-area:back; font-size:var(--font-caption); padding:6px 14px; border:0 }
  .header-actions :deep(.language-select__label) {display:none}
}
</style>
