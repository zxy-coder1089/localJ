<script setup lang="ts">
const showcase = import.meta.env.VITE_SHOWCASE === '1'
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { t } from '@/i18n'
import LanguageToggle from '@/components/LanguageToggle.vue'
import * as lab from '@/api/lab'
import type { ModelProfile } from '@/types/lab'

const profiles = ref<ModelProfile[]>([])
const busy = ref(false)
const saving = ref(false)
const modelId = ref<string>()
const modelOpen = ref(false)
const search = ref('')
const filtered = computed(() => {
  const query = search.value.trim().toLowerCase()
  return profiles.value.filter(p =>
    [p.name, p.model_name].some(s => s.toLowerCase().includes(query)))
})
const enabledCount = computed(() => profiles.value.filter(p => p.enabled).length)
function fieldsFor(profile?: ModelProfile) {
  return {
    name: profile?.name ?? '',
    model_name: profile?.model_name ?? '',
    api_url: profile?.api_url ?? '',
    key_env: profile?.key_env ?? '',
    api_key: '',
    clear_api_key: false,
    enabled: profile?.enabled ?? true,
    enable_thinking: profile?.enable_thinking ?? null,
    thinking_parameter: profile?.thinking_parameter ?? 'auto',
    max_tokens: profile?.max_tokens ?? 4096,
  }
}
const profileFields = ref(fieldsFor())

function message(e: unknown) {
  const err = e as { response?: { data?: { error?: string } }; message?: string }
  return err.response?.data?.error || err.message || String(e)
}

async function reload() {
  busy.value = true
  try {
    const { data } = await lab.listProfiles()
    profiles.value = data.data || []
  } catch (e) {
    ElMessage.error(t(message(e)))
  } finally {
    busy.value = false
  }
}
onMounted(reload)

function editModel(profile?: ModelProfile) {
  modelId.value = profile?.id
  profileFields.value = fieldsFor(profile)
  modelOpen.value = true
}

async function saveModel() {
  saving.value = true
  try {
    await lab.saveProfile({ ...profileFields.value }, modelId.value)
    await reload()
    modelOpen.value = false
    ElMessage.success(t("模型配置已保存"))
  } catch (e) { ElMessage.error(t(message(e))) }
  finally { saving.value = false }
}

async function removeModel(profile: ModelProfile) {
  try {
    await ElMessageBox.confirm(t("删除模型配置“{0}”？已完成任务中的模型快照会保留。", [profile.name]), t("删除模型配置"), { type: 'warning', confirmButtonText: t('确认'), cancelButtonText: t('取消') })
    await lab.deleteProfile(profile.id)
    await reload()
  } catch (e) { if (e !== 'cancel' && e !== 'close') ElMessage.error(t(message(e))) }
}
</script>

<template>
  <div>
    <el-card shadow="never" class="management-card" v-loading="busy">
      <div class="toolbar">
        <el-input v-model="search" clearable :placeholder="t('搜索显示名称或 API 模型名')" style="max-width:300px" />
        <span class="muted">{{ t('共 {0} 个配置，已启用 {1} 个', [profiles.length, enabledCount]) }}</span>
        <div class="actions">
          <el-button @click="reload">{{ t('刷新') }}</el-button>
          <el-button type="primary" v-if="!showcase" @click="editModel()">{{ t('添加模型') }}</el-button>
        </div>
      </div>
      <div class="mobile-list">
        <el-empty v-if="!filtered.length" :description="t('没有匹配的模型')" />
        <article v-for="row in filtered" :key="row.id" class="mobile-record">
          <div class="record-title"><b>{{ row.name }}</b></div>
          <p v-if="row.name !== row.model_name">{{ row.model_name }}</p>
          <p v-if="!showcase" class="muted endpoint">{{ row.api_url }}</p>
          <p>{{ row.enabled ? t('启用') : t('禁用') }}<span v-if="!showcase"> · {{ t('密钥：') }}{{ row.credential_configured ? t('已配置') : t('未配置') }}</span></p>
          <div v-if="!showcase" class="record-actions">
            <el-button link type="primary" @click="editModel(row)">{{ t('编辑') }}</el-button>
            <el-button link type="danger" @click="removeModel(row)">{{ t('删除') }}</el-button>
          </div>
        </article>
      </div>
      <el-table class="desktop-table" :data="filtered" :empty-text="t('没有匹配的模型')">
        <el-table-column prop="name" :label="t('显示名称')" min-width="180" />
        <el-table-column prop="model_name" :label="t('API 模型名')" min-width="190" />
        <el-table-column v-if="!showcase" prop="api_url" :label="t('API 地址')" min-width="240" />
        <el-table-column v-if="!showcase" :label="t('密钥')" width="100">
          <template #default="{ row }">{{ row.credential_configured ? t('已配置') : t('未配置') }}</template>
        </el-table-column>
        <el-table-column :label="t('状态')" width="100">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? t('启用') : t('禁用') }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="!showcase" :label="t('操作')" width="140" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="editModel(row)">{{ t('编辑') }}</el-button>
            <el-button link type="danger" @click="removeModel(row)">{{ t('删除') }}</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="modelOpen" destroy-on-close @closed="profileFields.api_key = ''" :title="modelId ? t('编辑模型配置') : t('添加模型')" width="min(630px, 94vw)" :close-on-click-modal="false">
      <template #header="{ titleId, titleClass }"><div class="dialog-heading"><span :id="titleId" :class="titleClass">{{ modelId ? t('编辑模型配置') : t('添加模型') }}</span><LanguageToggle /></div></template>
      <el-form label-position="top">
        <div class="form-grid"><el-form-item :label='t("显示名称")'><el-input v-model="profileFields.name" :placeholder='t("例如 Qwen3-8B")' /></el-form-item><el-form-item :label='t("API 模型名")'><el-input v-model="profileFields.model_name" :placeholder='t("接口要求的 model 名称")' /></el-form-item></div>
        <el-form-item :label='t("API 地址")'><el-input v-model="profileFields.api_url" placeholder="https://provider.example/v1/chat/completions" /></el-form-item>
        <el-form-item :label='t("API 密钥")'><el-input v-model="profileFields.api_key" type="password" show-password autocomplete="new-password" :placeholder="modelId ? t('留空保留已保存的密钥') : t('本地无认证服务可留空')" /></el-form-item>
        <el-form-item :label='t("或使用服务端环境变量")'><el-input v-model="profileFields.key_env" :placeholder='t("例如 LLM_API_KEY")' /></el-form-item>
        <div class="form-grid"><el-form-item :label='t("最大生成 token")'><el-input-number v-model="profileFields.max_tokens" :min="128" :max="16384" :step="128" /></el-form-item><el-form-item :label='t("思考模式（接口支持时）")'><el-select v-model="profileFields.enable_thinking"><el-option :label='t("使用接口默认值")' :value="null" /><el-option :label='t("关闭")' :value="false" /><el-option :label='t("开启")' :value="true" /></el-select></el-form-item></div>
        <el-form-item :label='t("思考参数格式")'><el-select v-model="profileFields.thinking_parameter"><el-option :label='t("自动识别（DeepSeek 官方地址使用 thinking.type）")' value="auto" /><el-option :label='t("thinking.type（DeepSeek 或兼容代理）")' value="thinking" /><el-option :label='t("enable_thinking（Qwen 等兼容服务）")' value="enable_thinking" /></el-select></el-form-item>
        <el-checkbox v-model="profileFields.enabled">{{ t("启用模型") }}</el-checkbox><el-checkbox v-if="modelId" v-model="profileFields.clear_api_key">{{ t("清除已保存密钥") }}</el-checkbox>
        <p class="muted note">{{ t("密钥保存在本机服务端；查询结果和评测导出不包含密钥。") }}</p>
      </el-form>
      <template #footer><el-button @click="modelOpen=false">{{ t("取消") }}</el-button><el-button type="primary" :loading="saving" @click="saveModel">{{ t("保存配置") }}</el-button></template>
    </el-dialog>
  </div>
</template>

<style scoped src="../styles/management.css"></style>
<style scoped>
.dialog-heading { display:flex; align-items:center; justify-content:space-between; gap:16px; padding-right:20px; min-width:0 }
.dialog-heading>span { overflow-wrap:anywhere }
.form-grid { display:grid; grid-template-columns:1fr 1fr; gap:18px }
.actions { margin-left:auto }
.note { margin-bottom:16px }
@media(max-width:640px) { .form-grid {grid-template-columns:1fr} }
</style>
