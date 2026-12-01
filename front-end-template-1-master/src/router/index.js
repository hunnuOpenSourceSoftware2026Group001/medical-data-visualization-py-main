import Vue from 'vue'
import VueRouter from 'vue-router'
import Index from '../views/Index.vue'
import TableData from '../views/TableData.vue'
import RealtimePush from '../views/RealtimePush.vue'
import TrafficAiChat from '../views/TrafficAiChat.vue'
import Pred from '../views/Pred.vue'

Vue.use(VueRouter)

const routes = [
  {
    path: '/',
    name: 'Index',
    component: Index,
    meta: { name: '道路风险总览' },
  },
  {
    path: '/tableData',
    name: 'TableData',
    component: TableData,
    meta: { name: '道路风险数据' },
  },
  {
    path: '/realtime-push',
    name: 'RealtimePush',
    component: RealtimePush,
    meta: { name: '实时推送演示' },
  },
  {
    path: '/traffic-ai',
    name: 'TrafficAiChat',
    component: TrafficAiChat,
    meta: { name: '交通AI问答' },
  },
  {
    path: '/pred',
    name: 'Pred',
    component: Pred,
    meta: { name: '风险预测' },
  },
  {
    path: '/ai-chat',
    redirect: '/traffic-ai',
    meta: { hidden: true },
  },
]

const router = new VueRouter({
  mode: 'history',
  base: process.env.BASE_URL,
  routes,
})

export default router
