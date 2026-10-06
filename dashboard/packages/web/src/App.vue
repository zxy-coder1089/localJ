<script setup lang="ts">
import { useRouter, useRoute } from 'vue-router'
import { computed } from 'vue'

const router = useRouter()
const route = useRoute()

const navItems = computed(() =>
  router.getRoutes()
    .filter((r) => r.meta?.title && !r.meta?.hidden)
    .map((r) => ({
      path: r.path,
      title: r.meta.title as string,
      icon: r.meta.icon as string,
    }))
)

const currentTitle = computed(() => (route.meta?.title as string) || '本地判题')

const iconMap: Record<string, string> = {
  Odometer: '📊',
  ScaleToOriginal: '⚖️',
  List: '🧾',
  Document: '📋',
  Tools: '🔧',
  DataAnalysis: '📉',
}
</script>

<template>
  <div class="app-layout">
    <aside class="app-sidebar">
      <div class="sidebar-logo">
        <div class="logo-icon">L</div>
        <div>
          <div class="logo-text">MCIBench</div>
          <div class="logo-sub">本地判题层</div>
        </div>
      </div>
      <nav class="sidebar-nav">
        <router-link
          v-for="item in navItems"
          :key="item.path"
          :to="item.path"
          class="nav-item"
          :class="{ active: route.path === item.path }"
        >
          <span class="nav-icon">{{ iconMap[item.icon] || '📄' }}</span>
          <span>{{ item.title }}</span>
        </router-link>
      </nav>
      <div style="padding: 14px 18px; font-size: 11px; line-height: 1.6; opacity: .55;">
        本地判题器的结果与「本地判 vs LeetCode 判」的一致性分析。<br />
        与主仪表盘（:8080）相互独立，可同时运行。
      </div>
    </aside>

    <div class="app-main">
      <header class="app-header">
        <h2>{{ currentTitle }}</h2>
        <div style="display: flex; align-items: center; gap: 12px;">
          <el-tag type="info" size="small" effect="plain">local-judge:1</el-tag>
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
</template>

<style scoped>
.nav-item {
  text-decoration: none;
}
</style>
