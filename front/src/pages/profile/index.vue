<template>
  <div class="profile-page">
    <div class="profile-card">
      <!-- 头像区 -->
      <div class="avatar-section">
        <div class="avatar">{{ userInfo.real_name ? userInfo.real_name.charAt(0) : '管' }}</div>
        <div class="avatar-info">
          <div class="name">{{ userInfo.real_name || '管理员' }}</div>
          <div class="role">{{ userInfo.position || '系统管理员' }}</div>
        </div>
      </div>

      <!-- 修改按钮 -->
      <div class="mode-switch">
        <button class="btn btn-primary" @click="openEditDialog">
          <el-icon><Edit /></el-icon> 修改信息
        </button>
      </div>

      <!-- 信息展示 -->
      <div class="info-grid">
        <div class="info-item">
          <label>用户名</label>
          <div class="info-value">{{ userInfo.username || '-' }}</div>
        </div>
        <div class="info-item">
          <label>真实姓名</label>
          <div class="info-value">{{ userInfo.real_name || '-' }}</div>
        </div>
        <div class="info-item">
          <label>手机号</label>
          <div class="info-value">{{ userInfo.phone || '-' }}</div>
        </div>
        <div class="info-item">
          <label>职位</label>
          <div class="info-value">{{ userInfo.position || '-' }}</div>
        </div>
        <div class="info-item">
          <label>部门</label>
          <div class="info-value">{{ userInfo.department || '-' }}</div>
        </div>
        <div class="info-item">
          <label>账号状态</label>
          <div class="info-value">
            <span class="status-tag" :class="userInfo.status === 1 ? 'active' : 'frozen'">
              {{ userInfo.status === 1 ? '激活' : '冻结' }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <!-- 人脸管理 -->
    <div class="face-card">
      <div class="face-card-header">
        <h3>人脸管理</h3>
        <span
          v-if="!faceStatusLoading && !faceStatusError"
          class="face-status-tag"
          :class="faceRegistered ? 'active' : 'unregistered'"
        >
          {{ faceRegistered ? '已录入' : '未录入' }}
        </span>
      </div>

      <div v-if="faceStatusLoading" class="face-loading">正在获取人脸状态...</div>

      <div v-else-if="faceStatusError" class="face-error">
        <span>{{ faceStatusError }}</span>
        <button class="btn" @click="loadFaceStatus">重试</button>
      </div>

      <template v-else>
        <div class="face-info-grid">
          <div class="face-info-item">
            <label>录入状态</label>
            <div class="info-value">{{ faceRegistered ? '已录入' : '未录入' }}</div>
          </div>
          <div class="face-info-item">
            <label>模板版本</label>
            <div class="info-value">
              {{ faceStatus.templateVersion ? 'v' + faceStatus.templateVersion : '-' }}
            </div>
          </div>
          <div class="face-info-item">
            <label>质量分</label>
            <div class="info-value">
              {{ faceStatus.qualityScore != null ? faceStatus.qualityScore + ' 分' : '-' }}
            </div>
          </div>
          <div class="face-info-item">
            <label>更新时间</label>
            <div class="info-value">{{ faceStatus.updatedAt || '-' }}</div>
          </div>
        </div>

        <div class="face-actions">
          <button
            v-if="!faceRegistered"
            class="btn btn-primary"
            @click="openFaceDialog('register')"
          >
            录入人脸
          </button>
          <template v-else>
            <button class="btn btn-primary" @click="openFaceDialog('update')">
              重新录入
            </button>
            <button class="btn btn-danger" :disabled="faceDeleting" @click="deleteFace">
              {{ faceDeleting ? '删除中...' : '删除人脸' }}
            </button>
          </template>
        </div>
      </template>
    </div>


    <!-- 主管：全部人脸管理 -->
    <div v-if="isSupervisor" class="face-card admin-face-card">
      <div class="face-card-header">
        <div>
          <h3>全部人脸管理</h3>
          <p class="admin-subtitle">主管可查看全部用户，并代用户录入、更新或删除人脸</p>
        </div>
        <span class="face-status-tag active">
          {{ adminRegisteredCount }} / {{ adminList.length }} 已录入
        </span>
      </div>

      <div v-if="adminLoading" class="face-loading">正在加载用户人脸列表...</div>
      <div v-else-if="adminError" class="face-error">
        <span>{{ adminError }}</span>
        <button class="btn btn-cancel" @click="loadAdminFaces">重试</button>
      </div>
      <template v-else>
        <div v-if="!adminList.length" class="face-loading">暂无可管理的用户</div>
        <div v-else class="admin-table-wrap">
          <table class="admin-face-table">
            <thead>
              <tr>
                <th>用户</th>
                <th>职位</th>
                <th>人脸状态</th>
                <th>版本</th>
                <th>质量分</th>
                <th>更新时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in adminList" :key="row.userId">
                <td>
                  <div class="admin-user-name">{{ row.realName || row.username }}</div>
                  <div class="admin-user-account">{{ row.username }}</div>
                </td>
                <td>{{ row.position || '-' }}</td>
                <td>
                  <span
                    class="face-status-tag"
                    :class="row.status === 1 ? 'active' : 'unregistered'"
                  >
                    {{ row.status === 1 ? '已录入' : '未录入' }}
                  </span>
                </td>
                <td>{{ row.status === 1 && row.templateVersion ? 'v' + row.templateVersion : '-' }}</td>
                <td>{{ row.qualityScore != null ? Number(row.qualityScore).toFixed(1) + ' 分' : '-' }}</td>
                <td>{{ formatAdminTime(row.updatedAt) }}</td>
                <td class="admin-actions">
                  <template v-if="Number(row.userId) !== Number(userInfo.user_id)">
                    <button class="btn btn-primary btn-sm" @click="openAdminFaceDialog(row)">
                      {{ row.status === 1 ? '更新人脸' : '录入人脸' }}
                    </button>
                    <button
                      v-if="row.status === 1"
                      class="btn btn-danger btn-sm"
                      :disabled="adminDeletingId === row.userId"
                      @click="deleteAdminFace(row)"
                    >
                      {{ adminDeletingId === row.userId ? '删除中...' : '删除' }}
                    </button>
                  </template>
                  <span v-else class="admin-self-tip">本人请到上方人脸管理验证密码后操作</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </div>

    <!-- 人脸采集弹窗 -->
    <div
      class="dialog-overlay"
      v-if="faceDialogVisible"
      @click.self="closeFaceDialog"
    >
      <div class="dialog-box face-dialog">
        <div class="dialog-header">
          <h3>{{ faceDialogMode === 'update' ? '重新录入人脸' : '录入人脸' }}</h3>
          <button class="dialog-close" @click="closeFaceDialog">&times;</button>
        </div>
        <div class="dialog-body">
          <div class="face-password-box">
            <div class="face-password-title">
              <span>身份验证</span>
              <span class="required">*</span>
            </div>
            <input
              type="password"
              v-model="facePassword"
              class="face-password-input"
              placeholder="请输入当前账号的登录密码"
              autocomplete="current-password"
              :disabled="faceSubmitting"
            />
            <p class="face-password-hint">人脸属于敏感信息，录入、更新或删除前必须验证登录密码。</p>
          </div>
          <FaceCapture
            title="采集人脸"
            hint="请正对摄像头，保持光线充足、无遮挡；未授权摄像头时可上传照片"
            :disabled="faceSubmitting"
            @captured="onFaceCaptured"
            @cleared="onFaceCleared"
          />
          <p v-if="faceDialogError" class="face-dialog-error">{{ faceDialogError }}</p>
        </div>
        <div class="dialog-footer">
          <button class="btn btn-cancel" @click="closeFaceDialog">取消</button>
          <button
            class="btn btn-primary"
            :disabled="!faceDialogFile || faceSubmitting"
            @click="submitFace"
          >
            {{ faceSubmitting ? '提交中...' : '确认提交' }}
          </button>
        </div>
      </div>
    </div>


    <!-- 主管：代用户录入/更新人脸弹窗 -->
    <div
      class="dialog-overlay"
      v-if="adminDialogVisible"
      @click.self="closeAdminFaceDialog"
    >
      <div class="dialog-box face-dialog">
        <div class="dialog-header">
          <h3>{{ adminDialogTitle }}</h3>
          <button class="dialog-close" @click="closeAdminFaceDialog">&times;</button>
        </div>
        <div class="dialog-body">
          <div class="admin-target-tip">
            目标用户：<strong>{{ adminDialogTarget.realName || adminDialogTarget.username }}</strong>
            （{{ adminDialogTarget.username }}）
          </div>
          <FaceCapture
            :key="'admin-' + adminDialogTarget.userId"
            title="采集人脸"
            hint="请让目标用户正对摄像头，保持光线充足、无遮挡；也可上传照片"
            :disabled="adminSubmitting"
            @captured="onAdminFaceCaptured"
            @cleared="onAdminFaceCleared"
          />
          <p v-if="adminDialogError" class="face-dialog-error">{{ adminDialogError }}</p>
        </div>
        <div class="dialog-footer">
          <button class="btn btn-cancel" @click="closeAdminFaceDialog">取消</button>
          <button
            class="btn btn-primary"
            :disabled="!adminDialogFile || adminSubmitting"
            @click="submitAdminFace"
          >
            {{ adminSubmitting ? '提交中...' : '确认保存' }}
          </button>
        </div>
      </div>
    </div>

    <!-- 修改信息弹窗 -->
    <div class="dialog-overlay" v-if="dialogVisible" @click.self="dialogVisible = false">
      <div class="dialog-box">
        <div class="dialog-header">
          <h3>修改个人信息</h3>
          <button class="dialog-close" @click="dialogVisible = false">&times;</button>
        </div>
        <div class="dialog-body">
          <div class="form-item">
            <label>用户名 <span class="required">*</span></label>
            <input type="text" v-model="editForm.username" placeholder="请输入用户名" />
          </div>
          <div class="form-item">
            <label>真实姓名 <span class="required">*</span></label>
            <input type="text" v-model="editForm.real_name" placeholder="请输入真实姓名" />
          </div>
          <div class="form-item">
            <label>手机号 <span class="required">*</span></label>
            <input type="text" v-model="editForm.phone" placeholder="请输入手机号" />
          </div>

          <!-- 密码修改区域 -->
          <div class="divider">
            <span>修改密码（选填）</span>
          </div>
          <div class="form-item">
            <label>旧密码</label>
            <input type="password" v-model="editForm.old_password" placeholder="请输入旧密码" />
          </div>
          <div class="form-item">
            <label>新密码</label>
            <input type="password" v-model="editForm.new_password" placeholder="请输入新密码" />
          </div>
          <div class="form-item">
            <label>确认新密码</label>
            <input type="password" v-model="editForm.confirm_password" placeholder="请再次输入新密码" />
          </div>
        </div>
        <div class="dialog-footer">
          <button class="btn btn-cancel" @click="dialogVisible = false">取消</button>
          <button class="btn btn-primary" @click="submitProfile">确认</button>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { Edit } from '@element-plus/icons-vue'
import { ElIcon, ElMessage, ElMessageBox } from 'element-plus'
import request from '@/utils/request.js'
import { encrypt } from '@/utils/crypto.js'
import FaceCapture from '@/components/FaceCapture.vue'

export default {
  name: 'ProfilePage',
  components: { Edit, ElIcon, FaceCapture },
  data() {
    return {
      dialogVisible: false,
      // ===== 人脸管理 =====
      faceStatusLoading: false,
      faceStatusError: '',
      faceRegistered: false,
      faceStatus: {
        status: 1,
        templateVersion: null,
        qualityScore: null,
        updatedAt: '',
      },
      faceDialogVisible: false,
      faceDialogMode: 'register', // register | update
      faceDialogFile: null,
      faceDialogError: '',
      facePassword: '',
      faceSubmitting: false,
      faceDeleting: false,
      // ===== 主管：全部人脸管理 =====
      adminList: [],
      adminLoading: false,
      adminError: '',
      adminLoaded: false,
      adminDialogVisible: false,
      adminDialogTarget: {},
      adminDialogFile: null,
      adminDialogError: '',
      adminSubmitting: false,
      adminDeletingId: null,
      userInfo: {
        user_id: null,
        username: '',
        real_name: '',
        phone: '',
        department: '',
        position: '',
        status: 1,
      },
      editForm: {
        user_id: null,
        username: '',
        real_name: '',
        phone: '',
        department: '',
        position: '',
        old_password: '',
        new_password: '',
        confirm_password: '',
      },
    }
  },
  computed: {
    isSupervisor() {
      const position = this.userInfo.position || ''
      return position.includes('主管') || position.includes('管理员')
    },
    adminRegisteredCount() {
      return this.adminList.filter((row) => row.status === 1).length
    },
    adminDialogTitle() {
      const name = this.adminDialogTarget.realName || this.adminDialogTarget.username || '用户'
      return (this.adminDialogTarget.status === 1 ? '更新人脸：' : '录入人脸：') + name
    },
  },
  watch: {
    'userInfo.position'(value) {
      if ((value || '').includes('主管') || (value || '').includes('管理员')) {
        this.loadAdminFaces()
      }
    },
  },
  mounted() {
    this.loadUserInfo()
    this.loadFaceStatus()
    if (this.isSupervisor) this.loadAdminFaces()
  },
  methods: {
    loadUserInfo() {
      // 优先从localStorage加载
      const stored = localStorage.getItem('userInfo')
      if (stored) {
        try {
          const data = JSON.parse(stored)
          if (data && data.user_id) {
            this.userInfo = {
              user_id: data.user_id,
              username: data.username || '',
              real_name: data.real_name || '',
              phone: data.phone || '',
              department: data.department || '',
              position: data.position || '',
              status: data.status != null ? data.status : 1,
            }
            return
          }
        } catch (e) {
          // ignore parse error
        }
      }
      // 无本地数据则尝试从后端获取
      this.fetchUserFromServer()
    },

    async fetchUserFromServer() {
      const stored = localStorage.getItem('userInfo')
      if (!stored) return
      try {
        const data = JSON.parse(stored)
        if (data.user_id) {
          const res = await request.get(`/user/${data.user_id}`)
          if (res.code === 200 && res.data) {
            this.userInfo = {
              user_id: res.data.user_id,
              username: res.data.username || '',
              real_name: res.data.real_name || '',
              phone: res.data.phone || '',
              department: res.data.department || '',
              position: res.data.position || '',
              status: res.data.status != null ? res.data.status : 1,
            }
            localStorage.setItem('userInfo', JSON.stringify(this.userInfo))
          }
        }
      } catch (e) {
        ElMessage.error('获取用户信息失败')
      }
    },

    openEditDialog() {
      this.editForm = {
        user_id: this.userInfo.user_id,
        username: this.userInfo.username,
        real_name: this.userInfo.real_name,
        phone: this.userInfo.phone,
        department: this.userInfo.department,
        position: this.userInfo.position,
        old_password: '',
        new_password: '',
        confirm_password: '',
      }
      this.dialogVisible = true
    },

    async submitProfile() {
      if (!this.editForm.username) {
        ElMessage.warning('请输入用户名')
        return
      }
      if (!this.editForm.real_name) {
        ElMessage.warning('请输入真实姓名')
        return
      }
      if (!this.editForm.phone) {
        ElMessage.warning('请输入手机号')
        return
      }

      // 密码修改相关校验
      const hasOldPwd = this.editForm.old_password.trim() !== ''
      const hasNewPwd = this.editForm.new_password.trim() !== ''
      const hasConfirmPwd = this.editForm.confirm_password.trim() !== ''

      if (hasOldPwd || hasNewPwd || hasConfirmPwd) {
        if (!hasOldPwd) {
          ElMessage.warning('请输入旧密码')
          return
        }
        if (!hasNewPwd) {
          ElMessage.warning('请输入新密码')
          return
        }
        if (hasNewPwd && this.editForm.new_password.length < 6) {
          ElMessage.warning('新密码长度不能少于6位')
          return
        }
        if (this.editForm.new_password !== this.editForm.confirm_password) {
          ElMessage.warning('两次输入的新密码不一致')
          return
        }
        if (this.editForm.old_password === this.editForm.new_password) {
          ElMessage.warning('新密码不能与旧密码相同')
          return
        }
      }

      const params = {
        user_id: this.editForm.user_id,
        username: this.editForm.username,
        real_name: this.editForm.real_name,
        phone: this.editForm.phone,
        department: this.editForm.department,
        position: this.editForm.position,
      }
      if (hasOldPwd && hasNewPwd) {
        params.old_password = await encrypt(this.editForm.old_password)
        params.new_password = await encrypt(this.editForm.new_password)
      }

      try {
        const res = await request.put('/user/profile', params)
        if (res.code === 200) {
          ElMessage.success('个人信息更新成功')
          this.dialogVisible = false
          // 更新本地存储和展示
          if (res.data) {
            this.userInfo = {
              user_id: res.data.user_id,
              username: res.data.username || '',
              real_name: res.data.real_name || '',
              phone: res.data.phone || '',
              department: res.data.department || '',
              position: res.data.position || '',
              status: res.data.status != null ? res.data.status : 1,
            }
            localStorage.setItem('userInfo', JSON.stringify(this.userInfo))
          }
        } else {
          ElMessage.error(res.msg || '更新失败')
        }
      } catch (e) {
        ElMessage.error('更新失败，请稍后重试')
      }
    },

    // ==================== 主管：全部人脸管理 ====================
    async loadAdminFaces() {
      if (this.adminLoading) return
      this.adminLoading = true
      this.adminError = ''
      try {
        const res = await request.get('/face/admin/list')
        if (res && res.code === 200) {
          this.adminList = res.data || []
          this.adminLoaded = true
        } else {
          this.adminError = (res && res.msg) || '获取用户人脸列表失败'
        }
      } catch (error) {
        this.adminError = this.getErrorMessage(error, '获取用户人脸列表失败，请稍后重试')
      } finally {
        this.adminLoading = false
      }
    },
    formatAdminTime(value) {
      if (!value) return '-'
      return String(value).replace('T', ' ').slice(0, 19)
    },
    openAdminFaceDialog(row) {
      this.adminDialogTarget = row || {}
      this.adminDialogFile = null
      this.adminDialogError = ''
      this.adminDialogVisible = true
    },
    closeAdminFaceDialog() {
      if (this.adminSubmitting) return
      this.adminDialogVisible = false
      this.adminDialogFile = null
      this.adminDialogError = ''
      this.adminDialogTarget = {}
    },
    onAdminFaceCaptured(file) {
      this.adminDialogFile = file
      this.adminDialogError = ''
    },
    onAdminFaceCleared() {
      this.adminDialogFile = null
    },
    async submitAdminFace() {
      if (this.adminSubmitting) return
      if (!this.adminDialogFile) {
        this.adminDialogError = '请先拍摄或上传人脸照片'
        return
      }
      const target = this.adminDialogTarget || {}
      if (!target.userId) {
        this.adminDialogError = '目标用户不存在'
        return
      }
      this.adminSubmitting = true
      this.adminDialogError = ''
      try {
        const formData = new FormData()
        formData.append('file', this.adminDialogFile)
        const res = await request.post('/face/admin/' + target.userId + '/update', formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 30000,
        })
        if (res && res.code === 200) {
          const quality = res.data && res.data.quality != null ? res.data.quality : null
          ElMessage.success('已保存该用户人脸' + (quality != null ? '，质量分 ' + quality : ''))
          this.adminDialogVisible = false
          this.adminDialogFile = null
          await this.loadAdminFaces()
          if (Number(target.userId) === Number(this.userInfo.user_id)) {
            await this.loadFaceStatus()
          }
        } else {
          this.adminDialogError = (res && res.msg) || '保存失败，请重试'
        }
      } catch (error) {
        this.adminDialogError = this.getErrorMessage(error, '保存失败，请检查网络后重试')
      } finally {
        this.adminSubmitting = false
      }
    },
    async deleteAdminFace(row) {
      try {
        await ElMessageBox.confirm(
          '确定删除「' + (row.realName || row.username) + '」的人脸吗？删除后该用户需重新录入才能刷脸登录。',
          '删除用户人脸',
          { confirmButtonText: '确定删除', cancelButtonText: '取消', type: 'warning' }
        )
      } catch (error) {
        return
      }
      this.adminDeletingId = row.userId
      try {
        const res = await request.delete('/face/admin/' + row.userId)
        if (res && res.code === 200) {
          ElMessage.success('已删除该用户人脸')
          await this.loadAdminFaces()
          if (Number(row.userId) === Number(this.userInfo.user_id)) {
            await this.loadFaceStatus()
          }
        } else {
          ElMessage.error((res && res.msg) || '删除失败，请稍后重试')
        }
      } catch (error) {
        ElMessage.error(this.getErrorMessage(error, '删除失败，请稍后重试'))
      } finally {
        this.adminDeletingId = null
      }
    },

    // ==================== 人脸管理 ====================
    // 从请求异常中提取后端业务提示，避免只提示“网络错误”
    getErrorMessage(error, fallback) {
      const backendMsg = error && error.response && error.response.data && error.response.data.msg
      if (backendMsg) return backendMsg
      const msg = error && error.message
      if (msg && !/network error/i.test(msg) && !/timeout/i.test(msg)) return msg
      return fallback
    },

    // 查询人脸录入状态 GET /face/status
    async loadFaceStatus() {
      this.faceStatusLoading = true
      this.faceStatusError = ''
      try {
        const res = await request.get('/face/status')
        // 兼容业务码非 200 但 data 中带 registered 的情况
        if (res && (res.code === 200 || (res.data && typeof res.data.registered === 'boolean'))) {
          const data = res.data || {}
          this.faceRegistered = !!data.registered
          this.faceStatus = {
            status: data.status != null ? data.status : 1,
            templateVersion: data.templateVersion != null ? data.templateVersion : null,
            qualityScore: data.qualityScore != null ? Number(data.qualityScore) : null,
            updatedAt: data.updatedAt || '',
          }
        } else {
          this.faceStatusError = (res && res.msg) || '获取人脸状态失败'
        }
      } catch (error) {
        this.faceStatusError = this.getErrorMessage(error, '人脸服务暂不可用，请稍后重试')
      } finally {
        this.faceStatusLoading = false
      }
    },

    openFaceDialog(mode) {
      this.faceDialogMode = mode === 'update' ? 'update' : 'register'
      this.faceDialogFile = null
      this.faceDialogError = ''
      this.facePassword = ''
      this.faceDialogVisible = true
    },

    closeFaceDialog() {
      if (this.faceSubmitting) return
      this.faceDialogVisible = false
      this.faceDialogFile = null
      this.faceDialogError = ''
      this.facePassword = ''
    },

    onFaceCaptured(file) {
      this.faceDialogFile = file
      this.faceDialogError = ''
    },

    onFaceCleared() {
      this.faceDialogFile = null
    },

    // 提交人脸：首次录入 POST /face/register，重新录入 PUT /face/me
    async submitFace() {
      if (this.faceSubmitting) return
      if (!this.faceDialogFile) {
        this.faceDialogError = '请先拍摄或上传人脸照片'
        return
      }
      if (!this.facePassword) {
        this.faceDialogError = '修改人脸前请输入登录密码'
        return
      }
      this.faceSubmitting = true
      this.faceDialogError = ''
      try {
        const formData = new FormData()
        formData.append('file', this.faceDialogFile)
        formData.append('password', await encrypt(this.facePassword))
        // 本项目的 request 默认 Content-Type 是 application/json，axios 1.x 会把 FormData 转成 JSON，
        // 因此 multipart 请求需要显式声明（boundary 由浏览器自动补全）。
        const config = {
          headers: { 'Content-Type': 'multipart/form-data' },
          // 人脸录入涉及特征提取，放宽超时时间
          timeout: 30000
        }
        const isUpdate = this.faceDialogMode === 'update'
        const res = isUpdate
          ? await request.put('/face/me', formData, config)
          : await request.post('/face/register', formData, config)

        if (res && res.code === 200) {
          const quality = res.data && res.data.quality != null ? res.data.quality : null
          ElMessage.success(
            (isUpdate ? '人脸重新录入成功' : '人脸录入成功') +
              (quality != null ? '，质量分 ' + quality : '')
          )
          this.faceDialogVisible = false
          this.faceDialogFile = null
          this.facePassword = ''
          await this.loadFaceStatus()
        } else {
          this.faceDialogError = (res && res.msg) || '人脸录入失败，请重试'
        }
      } catch (error) {
        console.error('人脸录入失败:', error)
        this.faceDialogError = this.getErrorMessage(error, '人脸录入失败，请检查网络后重试')
      } finally {
        this.faceSubmitting = false
      }
    },

    // 删除人脸 DELETE /face/me，删除前必须验证登录密码
    async deleteFace() {
      let password = ''
      try {
        const result = await ElMessageBox.prompt(
          '人脸属于敏感信息，删除前请输入当前账号的登录密码。',
          '验证密码后删除人脸',
          {
            confirmButtonText: '验证并删除',
            cancelButtonText: '取消',
            inputType: 'password',
            inputPlaceholder: '请输入登录密码',
            inputValidator: (value) => (value ? true : '请输入登录密码'),
            type: 'warning',
          }
        )
        password = result.value
      } catch (error) {
        // 取消删除
        return
      }
      if (!password) return
      this.faceDeleting = true
      try {
        const res = await request.delete('/face/me', {
          data: { password: await encrypt(password) },
        })
        if (res && res.code === 200) {
          ElMessage.success('人脸已删除')
          await this.loadFaceStatus()
        } else {
          ElMessage.error((res && res.msg) || '删除失败，请稍后重试')
        }
      } catch (error) {
        console.error('删除人脸失败:', error)
        ElMessage.error(this.getErrorMessage(error, '删除失败，请稍后重试'))
      } finally {
        this.faceDeleting = false
      }
    },
  }
}
</script>

<style scoped>
.profile-page {
  display: flex;
  flex-direction: column;
  gap: 20px;
  justify-content: flex-start;
}

.profile-card {
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  padding: 28px;
  width: 100%;
  max-width: 640px;
  box-shadow: var(--shadow-md);
}

.avatar-section {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 20px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border-light);
}
.avatar {
  width: 64px;
  height: 64px;
  border-radius: 50%;
  background: var(--primary);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 24px;
  font-weight: 700;
  color: var(--text-on-primary);
  flex-shrink: 0;
  box-shadow: var(--shadow-sm);
}
.avatar-info .name {
  font-size: 20px;
  font-weight: 600;
  color: var(--foreground);
  letter-spacing: -0.3px;
}
.avatar-info .role {
  font-size: 13px;
  color: var(--foreground-muted);
  margin-top: 2px;
}

.mode-switch { margin-bottom: 20px; }

.btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 20px;
  border: none;
  border-radius: var(--radius-md);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.2s ease;
}
.btn-primary {
  background: var(--primary);
  color: var(--text-on-primary);
}
.btn-primary:hover { background: var(--primary-hover); box-shadow: var(--shadow-sm); }
.btn-cancel {
  background: hsl(0, 0%, 96%);
  color: var(--foreground-regular);
  margin-left: 8px;
}
.btn-cancel:hover { background: hsl(0, 0%, 90%); }

.info-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}
.info-item { display: flex; flex-direction: column; gap: 4px; }
.info-item label { font-size: 12px; color: var(--foreground-muted); }
.info-value {
  height: 36px;
  padding: 0 12px;
  line-height: 36px;
  font-size: 14px;
  color: var(--foreground);
  background: var(--background-deep);
  border-radius: var(--radius-md);
}

.status-tag {
  display: inline-block;
  font-size: 12px;
  padding: 4px 12px;
  border-radius: var(--radius-sm);
  line-height: 1;
}
.status-tag.active { background: var(--success-bg); color: var(--success); }
.status-tag.frozen { background: var(--danger-bg); color: var(--danger); }

/* ========== 人脸管理 ========== */
.face-card {
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  padding: 24px 28px;
  width: 100%;
  max-width: 640px;
  box-shadow: var(--shadow-md);
}

.face-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--border-light);
}
.face-card-header h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--foreground);
}
.face-status-tag {
  display: inline-block;
  font-size: 12px;
  padding: 4px 12px;
  border-radius: var(--radius-sm);
  line-height: 1;
}
.face-status-tag.active { background: var(--success-bg); color: var(--success); }
.face-status-tag.unregistered { background: var(--warning-bg); color: var(--warning); }

.face-loading {
  padding: 18px 0;
  font-size: 13px;
  color: var(--foreground-muted);
  text-align: center;
}

.face-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  margin-bottom: 16px;
  background: var(--danger-bg);
  border-radius: var(--radius-md);
  color: var(--danger);
  font-size: 13px;
}

.face-info-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-bottom: 18px;
}
.face-info-item { display: flex; flex-direction: column; gap: 4px; }
.face-info-item label { font-size: 12px; color: var(--foreground-muted); }

.face-actions { display: flex; gap: 10px; }

.dialog-box.face-dialog { width: 480px; }

.face-password-box {
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  background: var(--background-deep);
}
.face-password-title {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--foreground);
}
.face-password-title .required { color: var(--danger); }
.face-password-input {
  width: 100%;
  height: 36px;
  box-sizing: border-box;
  padding: 0 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  background: var(--card);
  color: var(--foreground);
  font-size: 14px;
  outline: none;
}
.face-password-input:focus { border-color: var(--primary); }
.face-password-input:disabled { opacity: 0.65; cursor: not-allowed; }
.face-password-hint {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--foreground-muted);
}

.face-dialog-error {
  margin: 4px 0 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--danger);
}

/* ========== 主管：全部人脸管理 ========== */
.admin-face-card {
  max-width: 100%;
}
.admin-subtitle {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--foreground-muted);
}
.admin-self-tip { font-size: 12px; color: var(--foreground-muted); }

.admin-table-wrap {
  overflow-x: auto;
}
.admin-face-table {
  width: 100%;
  min-width: 760px;
  border-collapse: collapse;
  font-size: 13px;
}
.admin-face-table th {
  text-align: left;
  padding: 10px 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--foreground-muted);
  border-bottom: 1px solid var(--border-light);
  white-space: nowrap;
}
.admin-face-table td {
  padding: 10px 8px;
  color: var(--foreground-regular);
  border-bottom: 1px solid var(--border-light);
  vertical-align: middle;
}
.admin-user-name { font-weight: 600; color: var(--foreground); }
.admin-user-account { margin-top: 2px; font-size: 11px; color: var(--foreground-muted); }
.admin-actions { display: flex; gap: 6px; white-space: nowrap; }
.admin-target-tip {
  padding: 8px 12px;
  border-radius: var(--radius-md);
  background: var(--background-deep);
  color: var(--foreground-regular);
  font-size: 13px;
}
.btn-sm { padding: 5px 10px; font-size: 12px; }
.btn-danger {
  background: var(--danger);
  color: #fff;
}
.btn-danger:hover { opacity: 0.9; }

.dialog-overlay {
  position: fixed; top: 0; left: 0; right: 0; bottom: 0;
  background: rgba(0,0,0,0.4); z-index: 9999;
  display: flex; align-items: center; justify-content: center;
  backdrop-filter: blur(2px);
}
.dialog-box {
  background: var(--card);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  width: 500px; max-width: 92vw;
  max-height: 90vh;
  overflow-y: auto;
  box-shadow: var(--shadow-float);
}
.dialog-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 14px 20px; border-bottom: 1px solid var(--border-light);
  position: sticky; top: 0; background: var(--card); z-index: 1;
}
.dialog-header h3 { font-size: 16px; font-weight: 600; color: var(--foreground); margin: 0; }
.dialog-close {
  background: none; border: none; color: var(--foreground-placeholder);
  font-size: 22px; cursor: pointer; padding: 0; line-height: 1;
  transition: color 0.2s;
}
.dialog-close:hover { color: var(--foreground); }
.dialog-body { padding: 16px 20px; display: flex; flex-direction: column; gap: 12px; }
.dialog-footer {
  display: flex; justify-content: flex-end; gap: 8px;
  padding: 10px 20px 16px; border-top: 1px solid var(--border-light);
  position: sticky; bottom: 0; background: var(--card);
}

.form-item { display: flex; flex-direction: column; gap: 4px; }
.form-item label { font-size: 13px; color: var(--foreground-regular); font-weight: 500; }
.form-item .required { color: var(--danger); }
.form-item .hint { font-size: 11px; color: var(--foreground-placeholder); }
.form-item input {
  height: 34px; padding: 0 10px;
  border: 1px solid var(--input-border);
  border-radius: var(--radius-md); font-size: 13px; color: var(--foreground);
  outline: none; transition: all 0.2s ease;
}
.form-item input:focus {
  border-color: var(--primary);
  box-shadow: 0 0 0 2px hsl(var(--primary-h), var(--primary-s), 60% / 20%);
}
.form-item input:disabled {
  background: var(--background-deep); color: var(--foreground-muted); cursor: not-allowed;
}

.divider {
  display: flex; align-items: center; margin: 8px 0;
}
.divider::before, .divider::after {
  content: ''; flex: 1; height: 1px; background: var(--border-light);
}
.divider span { padding: 0 12px; font-size: 12px; color: var(--foreground-muted); }

@media (max-width: 768px) {
  .profile-card { padding: 16px; }
  .face-card { padding: 16px; }
  .face-info-grid { grid-template-columns: 1fr; }
  .info-grid { grid-template-columns: 1fr; }
  .avatar-section { flex-direction: column; text-align: center; }
}
</style>
