import React from 'react'
import ReactDOM from 'react-dom/client'
import { ConfigProvider, theme } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import App from './App'
import './styles.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: theme.darkAlgorithm,
        token: {
          colorPrimary: '#3b82f6',
          colorBgContainer: '#111c33',
          colorBgElevated: '#1e293b',
          colorText: '#e2e8f0',
          colorTextSecondary: '#94a3b8',
          colorBorder: '#334155',
        },
      }}
    >
      <App />
    </ConfigProvider>
  </React.StrictMode>,
)
