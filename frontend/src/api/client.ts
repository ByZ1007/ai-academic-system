import axios from 'axios'

const apiClient = axios.create({
  baseURL: '/api',
  timeout: 300000, // 5 分钟（大模型调用可能很长）
})

export default apiClient
