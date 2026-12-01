import { DiscussContent } from "@mail/core/public_web/discuss_content";
import { ChannelFolderExplorer } from "./folder_explorer";
import { Component, xml } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

export class ChannelFolderLauncher extends Component {
    static props = ["thread"];
    static template = xml`
        <div class="o-sgt-folder-launcher border-bottom px-3 py-2">
            <button class="btn btn-sm btn-outline-primary" t-on-click="open">
                <i class="fa fa-folder-open me-2"/>Hiện thư mục
            </button>
        </div>
    `;

    setup() {
        this.dialog = useService("dialog");
    }

    open() {
        this.dialog.add(ChannelFolderExplorer, { thread: this.props.thread });
    }
}

Object.assign(DiscussContent.components, { ChannelFolderLauncher });
