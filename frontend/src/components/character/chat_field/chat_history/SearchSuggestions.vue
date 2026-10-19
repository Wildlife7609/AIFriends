<script setup>
import { ref, onMounted, watch } from 'vue'

// Google 联网搜索的"搜索建议"：模型真的搜索了时，Google 条款要求在回复旁原样显示它返回的 HTML，
// 点击后打开 Google 搜索结果页。放进 Shadow DOM：样式和页面互不影响，也不算"框架嵌套"（条款不允许）。
// 按条款不能缓存，所以只在回复当时显示，不保存进聊天记录。
const props = defineProps({
    html: {
        type: String,
        required: true
    }
})

const host = ref(null)

// 只去掉能执行代码的部分（脚本、事件属性、javascript: 链接），不改动显示内容
function stripActiveContent(html) {
    const doc = new DOMParser().parseFromString(html, 'text/html')
    doc.querySelectorAll('script, iframe, object, embed').forEach(el => el.remove())
    doc.querySelectorAll('*').forEach(el => {
        for (const attr of [...el.attributes]) {
            const value = attr.value.trim().toLowerCase()
            if (attr.name.startsWith('on') || value.startsWith('javascript:')) el.removeAttribute(attr.name)
        }
    })
    // <style> 在 <head> 里，<a> 等在 <body> 里，两部分都要
    return doc.head.innerHTML + doc.body.innerHTML
}

function render() {
    if (!host.value) return
    const root = host.value.shadowRoot || host.value.attachShadow({ mode: 'open' })
    root.innerHTML = stripActiveContent(props.html)
}

onMounted(() => {
    render()
    // 在新标签页打开 Google 搜索结果，聊天页面保持不变
    host.value.shadowRoot.addEventListener('click', (e) => {
        const link = e.target.closest?.('a[href]')
        if (!link) return
        e.preventDefault()
        window.open(link.href, '_blank', 'noopener,noreferrer')
    })
})

watch(() => props.html, render)
</script>

<template>
    <!-- 宽度占满可用空间；搜索词太多时，Google 自己的内容可以左右滑动 -->
    <div ref="host" class="w-full overflow-x-auto"></div>
</template>
